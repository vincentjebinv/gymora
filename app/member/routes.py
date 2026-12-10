import io
from datetime import date, datetime, timedelta

import qrcode
import qrcode.image.svg
from flask import (Blueprint, Response, abort, flash, jsonify, redirect, render_template,
                   request, url_for)
from flask_login import current_user

from ..models import Attendance, Exercise, MaintenanceReport, Member, Notification, Payment, Plan, WorkoutPlan, db
from ..core import profile_page
from ..utils import (METHODS, PRIORITIES, badge, create_report, ensure_expiry_notification, field, fmt_d,
                     fmt_dt, fmt_t, form_values, last_months, money, month_range, notify_admins, paginate,
                     parse_date, role_required, link, progress)
from ..trainer import workout_context

bp = Blueprint("member", __name__, url_prefix="/member")
member_only = role_required("member")


def _me():
    return current_user.member or abort(403)


def _filter(name, label, type="text", options=None):
    return dict(name=name, label=label, type=type, options=options or [], value=request.args.get(name, ""))


# =============================== dashboard ===============================
@bp.route("/dashboard")
@member_only
def dashboard():
    m = _me()
    ensure_expiry_notification(m)
    ms = m.current_membership
    total_days = ((ms.end_date - ms.start_date).days + 1) if ms else 0
    used = min(total_days, max(0, (date.today() - ms.start_date).days + 1)) if ms else 0
    plans = sorted([p for p in m.workout_plans if p.is_active], key=lambda p: p.id, reverse=True)
    plan = plans[0] if plans else None
    today_name = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][date.today().weekday()]
    todays = [e for e in plan.exercises if e.day in (today_name, "Any")] if plan else []
    latest_pay = Payment.query.filter_by(member_id=m.id).order_by(Payment.id.desc()).first()
    att = Attendance.query.filter_by(member_id=m.id).order_by(Attendance.entry_time.desc())
    notes = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).limit(5).all()
    return render_template("member/dashboard.html", page_title="Dashboard", m=m, ms=ms, total_days=total_days,
                           pct=int(100 * used / total_days) if total_days else 0, plan=plan, todays=todays, today_name=today_name,
                           latest_pay=latest_pay, total_visits=att.count(), recent=att.limit(5).all(), notes=notes)


@bp.route("/profile", methods=["GET", "POST"])
@member_only
def profile():
    return profile_page()


# =============================== membership & renewal ===============================
@bp.route("/membership", methods=["GET", "POST"])
@member_only
def membership():
    m = _me()
    plans = Plan.query.filter_by(active=True).order_by(Plan.price).all()
    fields = [field("plan_id", "Choose a plan", "select", required=True,
                    options=[("", "Select a plan…")] + [(p.id, f"{p.name} · {p.duration_days} days · {money(p.price)}") for p in plans]),
              field("method", "How you paid", "select", required=True, options=[("", "Select…")] + METHODS),
              field("reference", "Payment reference", hint="UPI / transaction / receipt number, so the gym can verify it")]
    errors = {}
    if request.method == "POST":
        v = form_values(fields)
        plan = Plan.query.filter_by(id=int(v["plan_id"]), active=True).first() if v["plan_id"].isdigit() else None
        if not plan:
            errors["plan_id"] = "Select a plan."
        if not v["method"]:
            errors["method"] = "Select how you paid."
        if v["method"] in ("UPI", "BANK") and not v["reference"]:
            errors["reference"] = "Enter the transaction reference so it can be verified."
        if Payment.query.filter_by(member_id=m.id, status="PENDING").first():
            errors["plan_id"] = "You already have a renewal waiting for verification."
        if not errors:
            db.session.add(Payment(member_id=m.id, plan_id=plan.id, amount=plan.price, method=v["method"], reference=v["reference"]))
            notify_admins("Renewal payment to verify", f"{current_user.name} ({m.code}) requested {plan.name}.", "payment", "/admin/payments")
            db.session.commit()
            flash("Renewal request sent. Your membership is extended once the gym verifies your payment.", "success")
            return redirect(url_for("member.membership"))
    ms = m.current_membership
    pend = Payment.query.filter_by(member_id=m.id, status="PENDING").first()
    info = [("Plan", ms.plan.name if ms else "No membership yet"), ("Status", badge(m.status)),
            ("Start", fmt_d(ms.start_date) if ms else "—"), ("Expiry", fmt_d(ms.end_date) if ms else "—"),
            ("Days remaining", m.remaining_days if ms else "—"),
            ("Renewal payment", badge("PENDING") if pend else "None waiting")]
    hist = [[p.plan.name, fmt_d(x.start_date), fmt_d(x.end_date), badge("SUSPENDED" if x.suspended else "ACTIVE" if x.end_date >= date.today() else "EXPIRED")]
            for x in sorted(m.memberships, key=lambda x: x.end_date, reverse=True) for p in [x]]
    sections = [{"title": "Membership history",
                 "table": {"columns": ["Plan", "Start", "Expiry", "State"], "rows": hist, "empty": "No memberships yet."}}]
    return render_template("page_form.html", page_title="My Membership", fields=fields, errors=errors, info=info,
                           submit_label="Request renewal", cancel_url=url_for("member.dashboard"), sections=sections,
                           form_title="Renew or change plan",
                           note="Your membership is never activated by this form. The gym verifies your payment first.")


# =============================== QR code ===============================
@bp.route("/qr")
@member_only
def qr_code():
    m = _me()
    return render_template("member/qr.html", page_title="My QR Code", m=m)


@bp.route("/qr.svg")
@member_only
def qr_image():
    """QR generated by the backend from a random, rotatable token (never the member ID)."""
    m = _me()
    img = qrcode.make("FT1:" + m.qr_token, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return Response(buf.getvalue(), mimetype="image/svg+xml", headers={"Cache-Control": "no-store"})


@bp.post("/qr/refresh")
@member_only
def qr_refresh():
    m = _me()
    m.rotate_qr()
    db.session.commit()
    flash("A new QR code was generated. The old one no longer works.", "success")
    return redirect(url_for("member.qr_code"))


# =============================== attendance ===============================
@bp.route("/attendance")
@member_only
def attendance():
    m = _me()
    d_from, d_to = parse_date(request.args.get("from")), parse_date(request.args.get("to"))
    qs = Attendance.query.filter_by(member_id=m.id).order_by(Attendance.entry_time.desc())
    if d_from:
        qs = qs.filter(Attendance.entry_time >= datetime.combine(d_from, datetime.min.time()))
    if d_to:
        qs = qs.filter(Attendance.entry_time < datetime.combine(d_to + timedelta(days=1), datetime.min.time()))
    page = paginate(qs.all(), 10)
    rows = [[fmt_d(a.entry_time), fmt_t(a.entry_time), fmt_t(a.exit_time), badge(a.status)] for a in page.items]
    m0 = datetime.combine(date.today().replace(day=1), datetime.min.time())
    return render_template(
        "page_table.html", page_title="My Attendance", page=page, rows=rows,
        columns=["Date", "Entry Time", "Exit Time", "Status"],
        stats=[("Total visits", Attendance.query.filter_by(member_id=m.id).count(), "bi-calendar-check", ""),
               ("This month", Attendance.query.filter(Attendance.member_id == m.id, Attendance.entry_time >= m0).count(), "bi-calendar-month", "")],
        chart={"url": url_for("member.api_attendance"), "key": "monthly", "type": "bar", "title": "Visits per month"},
        filters=[_filter("from", "From", "date"), _filter("to", "To", "date")],
        empty=("No visits yet", "Scan your QR code at the entrance to record your first visit."))


@bp.route("/api/attendance")
@member_only
def api_attendance():
    m = _me()
    months = last_months(6)
    data = []
    for y, mo in months:
        s, e = month_range(y, mo)
        data.append(Attendance.query.filter(Attendance.member_id == m.id,
                                            Attendance.entry_time >= datetime.combine(s, datetime.min.time()),
                                            Attendance.entry_time < datetime.combine(e, datetime.min.time())).count())
    return jsonify(monthly={"labels": [date(y, mo, 1).strftime("%b %Y") for y, mo in months],
                            "datasets": [{"label": "Visits", "data": data}]})


# =============================== workout ===============================
@bp.route("/workout")
@member_only
def workout():
    m = _me()
    plans = sorted(m.workout_plans, key=lambda p: (p.is_active, p.id), reverse=True)
    plan = plans[0] if plans else None
    ctx = workout_context(plan, can_edit=False, can_mark=True) if plan else dict(plan=None, groups=[], can_edit=False, can_mark=False, days=[])
    return render_template("workout_detail.html", page_title="My Workout Plan", back_url=None, trainer=m.trainer, **ctx)


@bp.post("/api/exercises/<int:eid>/complete")
@member_only
def api_complete(eid):
    """Members can only toggle exercises in their own plans."""
    m = _me()
    ex = Exercise.query.join(WorkoutPlan).filter(Exercise.id == eid, WorkoutPlan.member_id == m.id).first()
    if not ex:
        return jsonify(message="Exercise not found."), 404
    ex.completed_at = None if ex.completed_at else datetime.now()
    db.session.commit()
    return jsonify(ok=True, completed=bool(ex.completed_at), progress=ex.plan.progress, done=ex.plan.done, total=ex.plan.total)


# =============================== payments ===============================
@bp.route("/payments")
@member_only
def payments():
    m = _me()
    status = request.args.get("status", "")
    items = [p for p in Payment.query.filter_by(member_id=m.id).order_by(Payment.id.desc()).all() if not status or p.status == status]
    page = paginate(items)
    rows = [[f"PAY-{p.id:05d}", p.plan.name, money(p.amount), fmt_d(p.paid_at or p.created_at), p.method or "—", badge(p.status)] for p in page.items]
    return render_template("page_table.html", page_title="Payment History", page=page, rows=rows,
                           columns=["Payment ID", "Membership Plan", "Amount", "Payment Date", "Payment Method", "Status"],
                           filters=[_filter("status", "Status", "select", [("", "All"), ("PENDING", "Pending"), ("PAID", "Paid"), ("FAILED", "Failed")])],
                           empty=("No payments yet", "Your payments will appear here."))


# =============================== equipment issue ===============================
@bp.route("/equipment-issue", methods=["GET", "POST"])
@member_only
def equipment_issue():
    from ..models import Equipment
    fields = [field("equipment_id", "Equipment", "select", required=True,
                    options=[("", "Select equipment…")] + [(e.id, f"{e.name} ({e.location or e.category})") for e in Equipment.query.order_by(Equipment.name)]),
              field("title", "Issue title", required=True), field("description", "Description", "textarea"),
              field("priority", "Priority", "select", options=PRIORITIES, value="MEDIUM")]
    errors = {}
    if request.method == "POST":
        v = form_values(fields)
        if not v["equipment_id"].isdigit():
            errors["equipment_id"] = "Select the equipment."
        if not v["title"]:
            errors["title"] = "Give the issue a short title."
        if not errors:
            create_report(int(v["equipment_id"]), v["title"], v["description"], v["priority"], current_user)
            db.session.commit()
            flash("Thanks. Your report was sent to the gym team.", "success")
            return redirect(url_for("member.equipment_issue"))
    mine = MaintenanceReport.query.filter_by(reported_by_id=current_user.id).order_by(MaintenanceReport.id.desc()).all()
    sections = [{"title": "My submitted reports",
                 "table": {"columns": ["Report", "Equipment", "Issue", "Priority", "Submitted", "Status", "Resolution"],
                           "rows": [[f"#{r.id}", r.equipment.name, r.title, badge(r.priority), fmt_d(r.created_at), badge(r.status),
                                     r.resolution_notes or "—"] for r in mine], "empty": "You have not reported any issues."}}]
    return render_template("page_form.html", page_title="Equipment Issue Report", fields=fields, errors=errors,
                           submit_label="Submit report", cancel_url=url_for("member.dashboard"), sections=sections,
                           form_title="Report a problem")


@bp.route("/notifications")
@member_only
def notifications():
    from ..core import notifications_page
    ensure_expiry_notification(_me())
    return notifications_page()
