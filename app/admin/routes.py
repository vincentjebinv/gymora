from datetime import date, datetime, timedelta

from flask import (Blueprint, abort, flash, jsonify, redirect, render_template,
                   request, url_for)
from flask_login import current_user

from ..models import (Attendance, Equipment, MaintenanceReport, Member, Membership,
                      Payment, Plan, Trainer, User, WorkoutPlan, db)
from ..core import profile_page
from ..utils import (METHODS, PRIORITIES, act, actions, apply_payment, badge, create_report,
                     field, fmt_d, fmt_dt, fmt_t, form_values, last_months, link, money,
                     month_range, next_code, notify, paginate, parse_date, progress,
                     role_required)

bp = Blueprint("admin", __name__, url_prefix="/admin")
admin_only = role_required("admin")

TRAINER_STATUSES = [("ACTIVE", "Active"), ("PENDING", "Pending approval"), ("INACTIVE", "Inactive"), ("REJECTED", "Rejected")]
MEMBER_STATUSES = [("ACTIVE", "Active"), ("EXPIRING_SOON", "Expiring soon"), ("EXPIRED", "Expired"),
                   ("SUSPENDED", "Suspended"), ("NONE", "No membership")]


def _trainer_options(blank="Unassigned"):
    return [("", blank)] + [(t.id, f"{t.user.name} ({t.code})") for t in
                            Trainer.query.filter_by(status="ACTIVE").all()]


def _plan_options(only_active=True, blank=None):
    q = Plan.query
    if only_active:
        q = q.filter_by(active=True)
    opts = [(p.id, f"{p.name} · {p.duration_days} days · {money(p.price)}") for p in q.order_by(Plan.price)]
    return ([("", blank)] if blank else []) + opts


def _notify_assignment(m):
    t = db.session.get(Trainer, m.trainer_id)
    if not t:
        return
    notify(t.user_id, "New member assigned", f"{m.user.name} ({m.code}) is now your member.", "membership", url_for("trainer.members"))
    notify(m.user_id, "Trainer assigned", f"{t.user.name} is now your trainer.", "membership", url_for("member.workout"))


def _filter(name, label, type="text", options=None):
    return dict(name=name, label=label, type=type, options=options or [],
                value=request.args.get(name, ""))


# =============================== dashboard ===============================
@bp.route("/dashboard")
@admin_only
def dashboard():
    members = Member.query.all()
    st = [m.status for m in members]
    today0 = datetime.combine(date.today(), datetime.min.time())
    m0, m1 = month_range(date.today().year, date.today().month)
    revenue = sum(p.amount for p in Payment.query.filter(
        Payment.status == "PAID", Payment.paid_at >= datetime.combine(m0, datetime.min.time()),
        Payment.paid_at < datetime.combine(m1, datetime.min.time())))
    pending = MaintenanceReport.query.filter(MaintenanceReport.status != "FIXED").all()
    stats = [
        ("Total Members", len(members), "bi-people", ""),
        ("Active Members", st.count("ACTIVE") + st.count("EXPIRING_SOON"), "bi-person-check", "success"),
        ("Expired Memberships", st.count("EXPIRED"), "bi-person-x", "error"),
        ("Total Trainers", Trainer.query.count(), "bi-person-badge", ""),
        ("Today's Attendance", Attendance.query.filter(Attendance.entry_time >= today0).count(), "bi-calendar-check", ""),
        ("Monthly Revenue", money(revenue), "bi-currency-rupee", "success"),
        ("Pending Maintenance", len(pending), "bi-wrench-adjustable", "warning"),
        ("Expiring Soon", st.count("EXPIRING_SOON"), "bi-hourglass-split", "warning"),
    ]
    recent_members = Member.query.order_by(Member.id.desc()).limit(5).all()
    recent_payments = Payment.query.order_by(Payment.id.desc()).limit(5).all()
    expiring = sorted([m for m in members if m.status == "EXPIRING_SOON"], key=lambda m: m.remaining_days)[:6]
    return render_template("admin/dashboard.html", page_title="Dashboard", stats=stats,
                           recent_members=recent_members, recent_payments=recent_payments,
                           expiring=expiring, pending_reports=pending[:5],
                           pending_trainers=Trainer.query.filter_by(status="PENDING").count())


@bp.route("/api/dashboard")
@admin_only
def api_dashboard():
    months = last_months(6)
    labels = [date(y, m, 1).strftime("%b %Y") for y, m in months]
    growth, rev = [], []
    for y, m in months:
        s, e = month_range(y, m)
        growth.append(Member.query.filter(Member.join_date < e).count())
        rev.append(sum(p.amount for p in Payment.query.filter(
            Payment.status == "PAID", Payment.paid_at >= datetime.combine(s, datetime.min.time()),
            Payment.paid_at < datetime.combine(e, datetime.min.time()))))
    days = [date.today() - timedelta(days=i) for i in range(6, -1, -1)]
    att = [Attendance.query.filter(Attendance.entry_time >= datetime.combine(d, datetime.min.time()),
                                   Attendance.entry_time < datetime.combine(d + timedelta(days=1), datetime.min.time())).count()
           for d in days]
    return jsonify(
        growth={"labels": labels, "datasets": [{"label": "Total members", "data": growth}]},
        revenue={"labels": labels, "datasets": [{"label": "Revenue (₹)", "data": rev}]},
        attendance={"labels": [d.strftime("%a %d") for d in days], "datasets": [{"label": "Check-ins", "data": att}]},
    )


# =============================== members ===============================
@bp.route("/members")
@admin_only
def members():
    q = request.args.get("q", "").strip().lower()
    status = request.args.get("status", "")
    d_from, d_to = parse_date(request.args.get("from")), parse_date(request.args.get("to"))
    rows_src = []
    for m in Member.query.order_by(Member.id.desc()).all():
        if q and q not in f"{m.user.name} {m.user.email} {m.code}".lower():
            continue
        if status and m.status != status:
            continue
        if d_from and m.join_date < d_from:
            continue
        if d_to and m.join_date > d_to:
            continue
        rows_src.append(m)
    page = paginate(rows_src)
    rows = []
    for m in page.items:
        ms = m.current_membership
        rows.append([m.code, link(m.user.name, url_for("admin.member_detail", mid=m.id)), m.user.email,
                     m.user.phone or "—", ms.plan.name if ms else "—", fmt_d(ms.start_date) if ms else "—",
                     fmt_d(ms.end_date) if ms else "—", badge(m.status),
                     actions(act("View", url_for("admin.member_detail", mid=m.id)),
                             act("Edit", url_for("admin.member_edit", mid=m.id)))])
    return render_template(
        "page_table.html", page_title="Members", page=page, rows=rows,
        columns=["Member ID", "Name", "Email", "Phone", "Membership", "Start Date", "Expiry Date", "Status", "Actions"],
        filters=[_filter("q", "Search name, email or ID", "search"),
                 _filter("status", "Status", "select", [("", "All statuses")] + MEMBER_STATUSES),
                 _filter("from", "Joined from", "date"), _filter("to", "Joined to", "date")],
        actions=[{"label": "Add member", "url": url_for("admin.member_new")}],
        empty=("No members found", "Try different filters or add a member."))


def _member_fields(new):
    f = [field("name", "Full name", required=True), field("email", "Email", "email", required=True),
         field("phone", "Phone", "tel"),
         field("trainer_id", "Assigned trainer", "select", options=_trainer_options(),
               hint=None if Trainer.query.filter_by(status="ACTIVE").count() else
               "No active trainers yet. Add a trainer or approve pending applications under Trainers first.")]
    if new:
        f.insert(3, field("password", "Temporary password", "password", required=True,
                          hint="At least 8 characters. The member can change it later."))
        f += [field("plan_id", "Membership plan (optional)", "select", options=_plan_options(blank="No plan yet")),
              field("method", "Payment received via", "select", options=[("", "Select…")] + METHODS,
                    hint="Required if a plan is chosen. Record only money you have actually received."),
              field("reference", "Receipt / reference no.")]
    else:
        f.append(field("active", "Account active", "checkbox"))
    return f


@bp.route("/members/new", methods=["GET", "POST"])
@admin_only
def member_new():
    fields, errors = _member_fields(True), {}
    if request.method == "POST":
        v = form_values(fields)
        email = v["email"].lower()
        if not v["name"]:
            errors["name"] = "Name is required."
        if "@" not in email:
            errors["email"] = "Enter a valid email address."
        elif User.query.filter_by(email=email).first():
            errors["email"] = "This email is already registered."
        if len(v["password"]) < 8:
            errors["password"] = "Password must be at least 8 characters."
        plan = db.session.get(Plan, int(v["plan_id"])) if v["plan_id"] else None
        if plan and not v["method"]:
            errors["method"] = "Select how the payment was received."
        if not errors:
            u = User(name=v["name"], email=email, phone=v["phone"], role="member")
            u.set_password(v["password"])
            db.session.add(u)
            db.session.flush()
            m = Member(user_id=u.id, code=next_code("FT-M", Member),
                       trainer_id=int(v["trainer_id"]) if v["trainer_id"] else None)
            if m.trainer_id:
                m.trainer_assigned_at = date.today()
            db.session.add(m)
            db.session.flush()
            if m.trainer_id:
                _notify_assignment(m)
            if plan:
                pay = Payment(member_id=m.id, plan_id=plan.id, amount=plan.price, method=v["method"],
                              reference=v["reference"])
                db.session.add(pay)
                db.session.flush()
                apply_payment(pay, current_user)
            db.session.commit()
            flash(f"Member {m.code} created.", "success")
            return redirect(url_for("admin.member_detail", mid=m.id))
    return render_template("page_form.html", page_title="Add member", fields=fields, errors=errors,
                           submit_label="Create member", cancel_url=url_for("admin.members"),
                           breadcrumbs=[("Members", url_for("admin.members")), ("Add", None)])


@bp.route("/members/<int:mid>/edit", methods=["GET", "POST"])
@admin_only
def member_edit(mid):
    m = db.session.get(Member, mid) or abort(404)
    fields, errors = _member_fields(False), {}
    for f in fields:
        f["value"] = {"name": m.user.name, "email": m.user.email, "phone": m.user.phone or "",
                      "trainer_id": m.trainer_id or "", "active": m.user.active}[f["name"]]
    if request.method == "POST":
        v = form_values(fields)
        email = v["email"].lower()
        other = User.query.filter(User.email == email, User.id != m.user_id).first()
        if not v["name"]:
            errors["name"] = "Name is required."
        if "@" not in email or other:
            errors["email"] = "Enter a valid, unused email address."
        if not errors:
            new_tr = int(v["trainer_id"]) if v["trainer_id"] else None
            if new_tr != m.trainer_id:
                m.trainer_id, m.trainer_assigned_at = new_tr, date.today()
                if new_tr:
                    db.session.flush()
                    _notify_assignment(m)
            m.user.name, m.user.email, m.user.phone, m.user.active = v["name"], email, v["phone"], v["active"]
            db.session.commit()
            flash("Member updated.", "success")
            return redirect(url_for("admin.member_detail", mid=m.id))
    return render_template("page_form.html", page_title=f"Edit {m.user.name}", fields=fields, errors=errors,
                           submit_label="Save changes", cancel_url=url_for("admin.member_detail", mid=m.id),
                           breadcrumbs=[("Members", url_for("admin.members")), (m.code, None)])


@bp.route("/members/<int:mid>")
@admin_only
def member_detail(mid):
    m = db.session.get(Member, mid) or abort(404)
    ms = m.current_membership
    att = Attendance.query.filter_by(member_id=m.id).order_by(Attendance.entry_time.desc()).limit(15).all()
    pays = Payment.query.filter_by(member_id=m.id).order_by(Payment.id.desc()).all()
    sections = [
        {"title": "Profile", "kv": [("Member ID", m.code), ("Name", m.user.name), ("Email", m.user.email),
                                    ("Phone", m.user.phone or "—"), ("Joined", fmt_d(m.join_date)),
                                    ("Account", badge("ACTIVE" if m.user.active else "INACTIVE"))]},
        {"title": "Membership", "kv": [
            ("Plan", ms.plan.name if ms else "—"), ("Status", badge(m.status)),
            ("Start", fmt_d(ms.start_date) if ms else "—"), ("Expiry", fmt_d(ms.end_date) if ms else "—"),
            ("Days remaining", m.remaining_days if ms else "—")]},
        {"title": "Assigned trainer", "kv": [
            ("Trainer", link(m.trainer.user.name, url_for("admin.trainer_detail", tid=m.trainer.id)) if m.trainer else "Unassigned"),
            ("Specialization", m.trainer.specialization if m.trainer else "—")]},
        {"title": "Attendance history (latest 15)",
         "table": {"columns": ["Date", "Entry", "Exit", "Status"],
                   "rows": [[fmt_d(a.entry_time), fmt_t(a.entry_time), fmt_t(a.exit_time), badge(a.status)] for a in att],
                   "empty": "No visits recorded yet."}},
        {"title": "Payment history",
         "table": {"columns": ["Payment ID", "Plan", "Amount", "Date", "Method", "Status"],
                   "rows": [[f"PAY-{p.id:05d}", p.plan.name, money(p.amount), fmt_d(p.created_at), p.method or "—", badge(p.status)] for p in pays],
                   "empty": "No payments yet."}},
    ]
    return render_template("page_detail.html", page_title=m.user.name, heading=f"{m.user.name} · {m.code}",
                           sections=sections, back_url=url_for("admin.members"),
                           actions=[{"label": "Assign trainer", "url": url_for("admin.member_assign_trainer", mid=m.id)},
                                    {"label": "Edit", "url": url_for("admin.member_edit", mid=m.id)},
                                    {"label": "Renew membership", "url": url_for("admin.renew", mid=m.id)}],
                           breadcrumbs=[("Members", url_for("admin.members")), (m.code, None)])


# =============================== trainers ===============================
def _trainer_fields(new):
    f = [field("name", "Full name", required=True), field("email", "Email", "email", required=True),
         field("phone", "Phone", "tel"), field("specialization", "Specialization"),
         field("availability", "Availability", hint="e.g. Mon-Sat 6am-12pm"),
         field("status", "Status", "select", options=TRAINER_STATUSES, value="ACTIVE")]
    if new:
        f.insert(3, field("password", "Temporary password", "password", required=True, hint="At least 8 characters"))
    return f


@bp.route("/trainers")
@admin_only
def trainers():
    q, status = request.args.get("q", "").strip().lower(), request.args.get("status", "")
    items = [t for t in Trainer.query.order_by(Trainer.id.desc()).all()
             if (not status or t.status == status)
             and (not q or q in f"{t.user.name} {t.user.email} {t.code} {t.specialization or ''}".lower())]
    page = paginate(items)
    rows = []
    for t in page.items:
        a = [act("View", url_for("admin.trainer_detail", tid=t.id)), act("Edit", url_for("admin.trainer_edit", tid=t.id))]
        if t.status in ("PENDING", "REJECTED"):
            a.append(act("Approve", url_for("admin.trainer_approve", tid=t.id), post=True,
                         confirm=f"Approve {t.user.name} as a trainer? They will be able to sign in."))
        if t.status == "PENDING":
            a.append(act("Reject", url_for("admin.trainer_reject", tid=t.id), post=True, danger=True,
                         confirm=f"Reject {t.user.name}'s application?"))
        rows.append([t.code, link(t.user.name, url_for("admin.trainer_detail", tid=t.id)), t.user.email, t.user.phone or "—",
                     t.specialization or "—", len(t.members), badge(t.status), actions(*a)])
    return render_template("page_table.html", page_title="Trainers", page=page, rows=rows,
                           columns=["Trainer ID", "Name", "Email", "Phone", "Specialization", "Assigned Members", "Status", "Actions"],
                           filters=[_filter("q", "Search trainers", "search"),
                                    _filter("status", "Status", "select", [("", "All statuses")] + TRAINER_STATUSES)],
                           actions=[{"label": "Add trainer", "url": url_for("admin.trainer_new")}],
                           empty=("No trainers yet", "Add your first trainer."))


@bp.route("/trainers/new", methods=["GET", "POST"])
@admin_only
def trainer_new():
    fields, errors = _trainer_fields(True), {}
    if request.method == "POST":
        v = form_values(fields)
        email = v["email"].lower()
        if not v["name"]:
            errors["name"] = "Name is required."
        if "@" not in email:
            errors["email"] = "Enter a valid email address."
        elif User.query.filter_by(email=email).first():
            errors["email"] = "This email is already registered."
        if len(v["password"]) < 8:
            errors["password"] = "Password must be at least 8 characters."
        if not errors:
            u = User(name=v["name"], email=email, phone=v["phone"], role="trainer")
            u.set_password(v["password"])
            db.session.add(u)
            db.session.flush()
            t = Trainer(user_id=u.id, code=next_code("FT-T", Trainer), specialization=v["specialization"],
                        availability=v["availability"], status=v["status"] or "ACTIVE")
            db.session.add(t)
            db.session.commit()
            flash(f"Trainer {t.code} created.", "success")
            return redirect(url_for("admin.trainer_detail", tid=t.id))
    return render_template("page_form.html", page_title="Add trainer", fields=fields, errors=errors,
                           submit_label="Create trainer", cancel_url=url_for("admin.trainers"))


@bp.post("/trainers/<int:tid>/approve")
@admin_only
def trainer_approve(tid):
    t = db.session.get(Trainer, tid) or abort(404)
    t.status = "ACTIVE"
    notify(t.user_id, "Trainer account approved", "You can now manage members and workout plans.", "membership")
    db.session.commit()
    flash(f"{t.user.name} is now an active trainer.", "success")
    return redirect(url_for("admin.trainers"))


@bp.post("/trainers/<int:tid>/reject")
@admin_only
def trainer_reject(tid):
    t = db.session.get(Trainer, tid) or abort(404)
    if t.status == "PENDING":
        t.status = "REJECTED"
        db.session.commit()
        flash(f"{t.user.name}'s application was rejected.", "success")
    return redirect(url_for("admin.trainers"))


@bp.route("/trainers/<int:tid>/edit", methods=["GET", "POST"])
@admin_only
def trainer_edit(tid):
    t = db.session.get(Trainer, tid) or abort(404)
    fields, errors = _trainer_fields(False), {}
    vals = {"name": t.user.name, "email": t.user.email, "phone": t.user.phone or "",
            "specialization": t.specialization or "", "availability": t.availability or "", "status": t.status}
    for f in fields:
        f["value"] = vals[f["name"]]
    if request.method == "POST":
        v = form_values(fields)
        email = v["email"].lower()
        if not v["name"]:
            errors["name"] = "Name is required."
        if "@" not in email or User.query.filter(User.email == email, User.id != t.user_id).first():
            errors["email"] = "Enter a valid, unused email address."
        if not errors:
            t.user.name, t.user.email, t.user.phone = v["name"], email, v["phone"]
            t.specialization, t.availability, t.status = v["specialization"], v["availability"], v["status"]
            db.session.commit()
            flash("Trainer updated.", "success")
            return redirect(url_for("admin.trainer_detail", tid=t.id))
    return render_template("page_form.html", page_title=f"Edit {t.user.name}", fields=fields, errors=errors,
                           submit_label="Save changes", cancel_url=url_for("admin.trainer_detail", tid=t.id))


@bp.route("/trainers/<int:tid>")
@admin_only
def trainer_detail(tid):
    t = db.session.get(Trainer, tid) or abort(404)
    sections = [
        {"title": "Trainer details", "kv": [("Trainer ID", t.code), ("Name", t.user.name), ("Email", t.user.email),
                                            ("Phone", t.user.phone or "—"), ("Specialization", t.specialization or "—"),
                                            ("Availability", t.availability or "—"), ("Status", badge(t.status))]},
        {"title": f"Assigned members ({len(t.members)})",
         "table": {"columns": ["Member ID", "Name", "Membership", "Assigned"],
                   "rows": [[m.code, link(m.user.name, url_for("admin.member_detail", mid=m.id)), badge(m.status), fmt_d(m.trainer_assigned_at)]
                            for m in t.members], "empty": "No members assigned yet."}},
    ]
    return render_template("page_detail.html", page_title=t.user.name, heading=f"{t.user.name} · {t.code}",
                           sections=sections, back_url=url_for("admin.trainers"),
                           actions=[{"label": "Assign members", "url": url_for("admin.trainer_assign_members", tid=t.id)},
                                    {"label": "Edit", "url": url_for("admin.trainer_edit", tid=t.id)}])


@bp.route("/members/<int:mid>/assign-trainer", methods=["GET", "POST"])
@admin_only
def member_assign_trainer(mid):
    m = db.session.get(Member, mid) or abort(404)
    opts = _trainer_options("Unassigned (no trainer)")
    fields = [field("trainer_id", "Trainer", "select", options=opts, value=m.trainer_id or "",
                    hint=None if len(opts) > 1 else "No active trainers yet. Add a trainer or approve pending applications under Trainers first.")]
    errors = {}
    if request.method == "POST":
        v = form_values(fields)
        new_tr = int(v["trainer_id"]) if v["trainer_id"].isdigit() else None
        if new_tr and not Trainer.query.filter_by(id=new_tr, status="ACTIVE").first():
            errors["trainer_id"] = "Choose an active trainer from the list."
        if not errors:
            if new_tr != m.trainer_id:
                m.trainer_id, m.trainer_assigned_at = new_tr, (date.today() if new_tr else None)
                if new_tr:
                    db.session.flush()
                    _notify_assignment(m)
                db.session.commit()
            flash(f"{m.user.name} is now assigned to {db.session.get(Trainer, new_tr).user.name}." if new_tr
                  else f"{m.user.name} no longer has a trainer.", "success")
            return redirect(url_for("admin.member_detail", mid=m.id))
    info = [("Member", f"{m.user.name} ({m.code})"),
            ("Current trainer", m.trainer.user.name if m.trainer else "Unassigned")]
    return render_template("page_form.html", page_title="Assign trainer", fields=fields, errors=errors, info=info,
                           submit_label="Save assignment", cancel_url=url_for("admin.member_detail", mid=m.id),
                           breadcrumbs=[("Members", url_for("admin.members")), (m.code, url_for("admin.member_detail", mid=m.id)), ("Assign trainer", None)])


@bp.route("/trainers/<int:tid>/assign-members", methods=["GET", "POST"])
@admin_only
def trainer_assign_members(tid):
    t = db.session.get(Trainer, tid) or abort(404)
    if t.status != "ACTIVE":
        flash("Approve this trainer (set status to Active) before assigning members.", "warning")
        return redirect(url_for("admin.trainer_detail", tid=t.id))
    candidates = [m for m in Member.query.order_by(Member.id).all() if m.trainer_id != t.id and m.user.active]
    fields = [field("member_ids", "Members to assign", "checkgroup",
                    options=[(m.id, f"{m.user.name} ({m.code}) · {'trainer: ' + m.trainer.user.name if m.trainer else 'unassigned'}") for m in candidates],
                    value=[])]
    errors = {}
    if request.method == "POST":
        v = form_values(fields)
        ids = {int(i) for i in v["member_ids"] if i.isdigit()} & {m.id for m in candidates}
        if not ids:
            errors["member_ids"] = "Tick at least one member."
        else:
            for m in candidates:
                if m.id in ids:
                    m.trainer_id, m.trainer_assigned_at = t.id, date.today()
                    db.session.flush()
                    _notify_assignment(m)
            db.session.commit()
            flash(f"{len(ids)} member(s) assigned to {t.user.name}.", "success")
            return redirect(url_for("admin.trainer_detail", tid=t.id))
    info = [("Trainer", f"{t.user.name} ({t.code})"), ("Currently assigned", len(t.members))]
    return render_template("page_form.html", page_title="Assign members", fields=fields, errors=errors, info=info,
                           submit_label="Assign selected members", cancel_url=url_for("admin.trainer_detail", tid=t.id),
                           note=None if candidates else "Every member is already assigned to this trainer.")


# =============================== plans ===============================
def _plan_fields():
    return [field("name", "Plan name", required=True), field("duration_days", "Duration (days)", "number", required=True),
            field("price", "Price (₹)", "number", required=True), field("description", "Description", "textarea"),
            field("features", "Features", "textarea", hint="One feature per line"),
            field("active", "Plan is active", "checkbox", value=True)]


@bp.route("/plans")
@admin_only
def plans():
    return render_template("admin/plans.html", page_title="Membership Plans",
                           plans=Plan.query.order_by(Plan.price).all())


def _save_plan(p, v, errors):
    try:
        days, price = int(v["duration_days"]), float(v["price"])
        if days < 1 or price < 0:
            raise ValueError
    except ValueError:
        errors["duration_days"] = "Enter a duration of at least 1 day and a valid price."
    if not v["name"]:
        errors["name"] = "Plan name is required."
    if errors:
        return False
    p.name, p.duration_days, p.price = v["name"], days, price
    p.description, p.features, p.active = v["description"], v["features"], v["active"]
    return True


@bp.route("/plans/new", methods=["GET", "POST"])
@admin_only
def plan_new():
    fields, errors = _plan_fields(), {}
    if request.method == "POST":
        v, p = form_values(fields), Plan()
        if _save_plan(p, v, errors):
            db.session.add(p)
            db.session.commit()
            flash("Plan created.", "success")
            return redirect(url_for("admin.plans"))
    return render_template("page_form.html", page_title="Add plan", fields=fields, errors=errors,
                           submit_label="Create plan", cancel_url=url_for("admin.plans"))


@bp.route("/plans/<int:pid>/edit", methods=["GET", "POST"])
@admin_only
def plan_edit(pid):
    p = db.session.get(Plan, pid) or abort(404)
    fields, errors = _plan_fields(), {}
    vals = {"name": p.name, "duration_days": p.duration_days, "price": p.price, "description": p.description or "",
            "features": p.features or "", "active": p.active}
    for f in fields:
        f["value"] = vals[f["name"]]
    if request.method == "POST":
        v = form_values(fields)
        if _save_plan(p, v, errors):
            db.session.commit()
            flash("Plan updated.", "success")
            return redirect(url_for("admin.plans"))
    return render_template("page_form.html", page_title=f"Edit {p.name}", fields=fields, errors=errors,
                           submit_label="Save changes", cancel_url=url_for("admin.plans"))


@bp.post("/plans/<int:pid>/toggle")
@admin_only
def plan_toggle(pid):
    p = db.session.get(Plan, pid) or abort(404)
    p.active = not p.active
    db.session.commit()
    flash(f"{p.name} is now {'active' if p.active else 'inactive'}.", "success")
    return redirect(url_for("admin.plans"))


# =============================== membership tracking ===============================
@bp.route("/membership-tracking")
@admin_only
def membership_tracking():
    q = request.args.get("q", "").strip().lower()
    status = request.args.get("status", "")
    all_m = Member.query.order_by(Member.id).all()
    counts = {s: sum(1 for m in all_m if m.status == s) for s, _ in MEMBER_STATUSES}
    items = [m for m in all_m if m.current_membership and (not status or m.status == status)
             and (not q or q in f"{m.user.name} {m.code}".lower())]
    items.sort(key=lambda m: m.remaining_days)
    page = paginate(items)
    rows = []
    for m in page.items:
        ms, days = m.current_membership, m.remaining_days
        pend = Payment.query.filter_by(member_id=m.id, status="PENDING").first()
        alert = ""
        if m.status in ("ACTIVE", "EXPIRING_SOON"):
            if days <= 3:
                alert = {"text": "≤ 3 days left", "cls": "badge badge--error"}
            elif days <= 7:
                alert = {"text": "≤ 7 days left", "cls": "badge badge--warning"}
        renewal = ("Payment pending" if pend else "Renewal due" if m.status in ("EXPIRED", "EXPIRING_SOON") else
                   "Suspended" if m.status == "SUSPENDED" else "Up to date")
        rows.append([m.code, link(m.user.name, url_for("admin.member_detail", mid=m.id)), ms.plan.name,
                     fmt_d(ms.start_date), fmt_d(ms.end_date), days if days >= 0 else f"Expired {-days}d ago",
                     alert or "—", badge(m.status), renewal,
                     actions(act("Renew", url_for("admin.renew", mid=m.id)),
                             act("Resume" if ms.suspended else "Suspend", url_for("admin.membership_suspend", mid=m.id),
                                 post=True, confirm=f"{'Resume' if ms.suspended else 'Suspend'} {m.user.name}'s membership?"))])
    return render_template(
        "page_table.html", page_title="Membership Tracking", page=page, rows=rows,
        columns=["Member ID", "Name", "Plan", "Start Date", "Expiry Date", "Days Left", "Alert", "Status", "Renewal", "Actions"],
        stats=[("Active", counts["ACTIVE"], "bi-check-circle", "success"),
               ("Expiring soon", counts["EXPIRING_SOON"], "bi-hourglass-split", "warning"),
               ("Expired", counts["EXPIRED"], "bi-x-circle", "error"),
               ("Suspended", counts["SUSPENDED"], "bi-pause-circle", "")],
        filters=[_filter("q", "Search member", "search"),
                 _filter("status", "Status", "select", [("", "All statuses")] + MEMBER_STATUSES[:4])],
        empty=("No memberships found", "Memberships appear here once members have a plan."))


@bp.post("/membership-tracking/<int:mid>/suspend")
@admin_only
def membership_suspend(mid):
    m = db.session.get(Member, mid) or abort(404)
    ms = m.current_membership or abort(404)
    ms.suspended = not ms.suspended
    notify(m.user_id, "Membership " + ("suspended" if ms.suspended else "resumed"),
           "Please contact the front desk for details." if ms.suspended else "You can use the gym again.", "membership")
    db.session.commit()
    flash(f"Membership {'suspended' if ms.suspended else 'resumed'}.", "success")
    return redirect(request.referrer or url_for("admin.membership_tracking"))


@bp.route("/members/<int:mid>/renew", methods=["GET", "POST"])
@admin_only
def renew(mid):
    m = db.session.get(Member, mid) or abort(404)
    fields = [field("plan_id", "Membership plan", "select", required=True, options=[("", "Select a plan…")] + _plan_options()),
              field("method", "Payment received via", "select", required=True, options=[("", "Select…")] + METHODS),
              field("reference", "Receipt / reference no.")]
    errors = {}
    if request.method == "POST":
        v = form_values(fields)
        plan = db.session.get(Plan, int(v["plan_id"])) if v["plan_id"].isdigit() else None
        if not plan or not plan.active:
            errors["plan_id"] = "Select an active plan."
        if not v["method"]:
            errors["method"] = "Select how the payment was received."
        if not errors:
            pay = Payment(member_id=m.id, plan_id=plan.id, amount=plan.price, method=v["method"], reference=v["reference"])
            db.session.add(pay)
            db.session.flush()
            ms = apply_payment(pay, current_user)
            db.session.commit()
            flash(f"Payment of {money(pay.amount)} recorded. Membership active until {fmt_d(ms.end_date)}.", "success")
            return redirect(url_for("admin.member_detail", mid=m.id))
    cur = m.current_membership
    info = [("Member", f"{m.user.name} ({m.code})"), ("Current status", badge(m.status)),
            ("Current expiry", fmt_d(cur.end_date) if cur else "—")]
    return render_template("page_form.html", page_title="Renew membership", fields=fields, errors=errors, info=info,
                           submit_label="Record payment and renew", cancel_url=url_for("admin.member_detail", mid=m.id),
                           note="The membership is only created when this payment is recorded as received. Nothing is activated without it.")


# =============================== payments ===============================
@bp.route("/payments")
@admin_only
def payments():
    q, status = request.args.get("q", "").strip().lower(), request.args.get("status", "")
    items = [p for p in Payment.query.order_by(Payment.id.desc()).all()
             if (not status or p.status == status)
             and (not q or q in f"{p.member.user.name} {p.member.code} {p.reference or ''} PAY-{p.id:05d}".lower())]
    page = paginate(items)
    rows = []
    for p in page.items:
        a = []
        if p.status == "PENDING":
            a = [act("Verify & activate", url_for("admin.payment_verify", pid=p.id), post=True,
                     confirm=f"Confirm you received {money(p.amount)} from {p.member.user.name}? The membership will be activated."),
                 act("Reject", url_for("admin.payment_reject", pid=p.id), post=True, danger=True,
                     confirm="Reject this payment?")]
        rows.append([f"PAY-{p.id:05d}", link(p.member.user.name, url_for("admin.member_detail", mid=p.member_id)),
                     p.plan.name, money(p.amount), fmt_d(p.created_at), p.method or "—", p.reference or "—",
                     badge(p.status), actions(*a) if a else "—"])
    total_paid = sum(p.amount for p in items if p.status == "PAID")
    return render_template(
        "page_table.html", page_title="Payments", page=page, rows=rows,
        columns=["Payment ID", "Member", "Plan", "Amount", "Date", "Method", "Reference", "Status", "Actions"],
        stats=[("Paid (filtered)", money(total_paid), "bi-cash-coin", "success"),
               ("Pending verification", sum(1 for p in items if p.status == "PENDING"), "bi-hourglass-split", "warning")],
        filters=[_filter("q", "Search member or reference", "search"),
                 _filter("status", "Status", "select", [("", "All"), ("PENDING", "Pending"), ("PAID", "Paid"), ("FAILED", "Failed")])],
        empty=("No payments found", "Payments appear here when members renew or are enrolled."))


@bp.post("/payments/<int:pid>/verify")
@admin_only
def payment_verify(pid):
    p = db.session.get(Payment, pid) or abort(404)
    if p.status != "PENDING":
        flash("This payment has already been processed.", "warning")
    else:
        ms = apply_payment(p, current_user)
        db.session.commit()
        flash(f"Payment verified. Membership active until {fmt_d(ms.end_date)}.", "success")
    return redirect(url_for("admin.payments"))


@bp.post("/payments/<int:pid>/reject")
@admin_only
def payment_reject(pid):
    p = db.session.get(Payment, pid) or abort(404)
    if p.status == "PENDING":
        p.status, p.verified_by_id = "FAILED", current_user.id
        notify(p.member.user_id, "Payment not verified", "We could not verify your payment. Please contact the front desk.", "payment")
        db.session.commit()
        flash("Payment rejected.", "success")
    return redirect(url_for("admin.payments"))


# =============================== QR scanner ===============================
@bp.route("/qr-scanner")
@admin_only
def qr_scanner():
    return render_template("admin/qr_scanner.html", page_title="QR Scanner")


@bp.post("/api/qr/verify")
@admin_only
def api_qr_verify():
    """Backend decides entry. Accepts {token} from a scanned QR or {member_code} for manual lookup."""
    data = request.get_json(silent=True) or {}
    token, code = (data.get("token") or "").strip(), (data.get("member_code") or "").strip().upper()
    if not token and not code:
        return jsonify(status="BAD_REQUEST", approved=False, message="Nothing to verify.",
                       reason="Provide a QR code or a member ID."), 400
    member = None
    if token:
        member = Member.query.filter_by(qr_token=token[4:] if token.startswith("FT1:") else token).first()
    else:
        member = Member.query.filter_by(code=code).first()
    now = datetime.now()
    if not member:
        return jsonify(status="NOT_FOUND", approved=False, message="Member not found.",
                       reason="This QR code is not valid. It may be outdated (a new code was generated) or not a GYMORA code.", time=fmt_t(now))
    ms = member.current_membership
    info = {"name": member.user.name, "member_id": member.code, "plan": ms.plan.name if ms else "—",
            "expiry": fmt_d(ms.end_date) if ms else "—", "status": member.status,
            "trainer": member.trainer.user.name if member.trainer else "—"}
    open_rec = (Attendance.query.filter_by(member_id=member.id, exit_time=None)
                .order_by(Attendance.entry_time.desc()).first())
    if open_rec:  # already inside: this scan is an exit (unless it is an immediate double-scan)
        secs = (now - open_rec.entry_time).total_seconds()
        if secs < 60:
            return jsonify(status="DUPLICATE", approved=False, member=info, time=fmt_t(now),
                           message="Already checked in.",
                           reason=f"Entry was recorded {int(secs)} second(s) ago at {fmt_t(open_rec.entry_time)}. Scan again later to record exit.")
        open_rec.exit_time = now
        db.session.commit()
        return jsonify(status="EXIT_RECORDED", approved=True, member=info, time=fmt_t(now),
                       message="Exit recorded.", entry_time=fmt_t(open_rec.entry_time), exit_time=fmt_t(now))
    if member.status in ("ACTIVE", "EXPIRING_SOON"):
        db.session.add(Attendance(member_id=member.id, entry_time=now))
        db.session.commit()
        extra = f"Membership expires in {member.remaining_days} day(s)." if member.status == "EXPIRING_SOON" else ""
        return jsonify(status="ENTRY_APPROVED", approved=True, member=info, time=fmt_t(now),
                       message="Entry approved. Attendance recorded.", entry_time=fmt_t(now), note=extra)
    reasons = {"EXPIRED": f"Membership expired on {info['expiry']}.", "SUSPENDED": "Membership is suspended.",
               "NONE": "This member has no membership plan."}
    return jsonify(status="REJECTED", approved=False, member=info, time=fmt_t(now),
                   message="Entry rejected.", reason=reasons.get(member.status, "Membership is not active."))


# =============================== attendance ===============================
@bp.route("/attendance")
@admin_only
def attendance():
    q = request.args.get("q", "").strip().lower()
    d_from, d_to = parse_date(request.args.get("from")), parse_date(request.args.get("to"))
    qs = Attendance.query.order_by(Attendance.entry_time.desc())
    if d_from:
        qs = qs.filter(Attendance.entry_time >= datetime.combine(d_from, datetime.min.time()))
    if d_to:
        qs = qs.filter(Attendance.entry_time < datetime.combine(d_to + timedelta(days=1), datetime.min.time()))
    elif not d_from:
        pass
    items = [a for a in qs.all() if not q or q in f"{a.member.user.name} {a.member.code}".lower()]
    today0 = datetime.combine(date.today(), datetime.min.time())
    m0 = datetime.combine(date.today().replace(day=1), datetime.min.time())
    page = paginate(items, 12)
    rows = [[link(a.member.user.name, url_for("admin.member_detail", mid=a.member_id)), a.member.code, fmt_d(a.entry_time),
             fmt_t(a.entry_time), fmt_t(a.exit_time), badge(a.status)] for a in page.items]
    return render_template(
        "page_table.html", page_title="Attendance", page=page, rows=rows,
        columns=["Member", "Member ID", "Date", "Entry", "Exit", "Status"],
        stats=[("Today's check-ins", Attendance.query.filter(Attendance.entry_time >= today0).count(), "bi-box-arrow-in-right", ""),
               ("Currently inside", Attendance.query.filter_by(exit_time=None).count(), "bi-person-walking", "success"),
               ("This month", Attendance.query.filter(Attendance.entry_time >= m0).count(), "bi-calendar-month", "")],
        filters=[_filter("q", "Search member", "search"), _filter("from", "From", "date"), _filter("to", "To", "date")],
        empty=("No attendance records", "Records appear when members scan their QR code."))


# =============================== equipment ===============================
AVAIL = [("AVAILABLE", "Available"), ("UNDER_REPAIR", "Under repair"), ("UNAVAILABLE", "Unavailable")]


def _equip_fields():
    return [field("name", "Equipment name", required=True), field("category", "Category", required=True),
            field("location", "Location"), field("availability", "Availability", "select", options=AVAIL, value="AVAILABLE"),
            field("last_maintenance", "Last maintenance date", "date")]


@bp.route("/equipment")
@admin_only
def equipment():
    q, av = request.args.get("q", "").strip().lower(), request.args.get("availability", "")
    items = [e for e in Equipment.query.order_by(Equipment.id.desc()).all()
             if (not av or e.availability == av) and (not q or q in f"{e.name} {e.code} {e.category}".lower())]
    page = paginate(items)
    rows = [[e.code, link(e.name, url_for("admin.equipment_detail", eid=e.id)), e.category or "—", e.location or "—",
             badge(e.availability), (f"{len(e.open_reports)} open issue(s)" if e.open_reports else "No open issues"),
             fmt_d(e.last_maintenance), actions(act("View", url_for("admin.equipment_detail", eid=e.id)),
                                                act("Edit", url_for("admin.equipment_edit", eid=e.id)))] for e in page.items]
    return render_template("page_table.html", page_title="Equipment Management", page=page, rows=rows,
                           columns=["Equipment ID", "Name", "Category", "Location", "Availability", "Maintenance Status", "Last Maintenance", "Actions"],
                           filters=[_filter("q", "Search equipment", "search"),
                                    _filter("availability", "Availability", "select", [("", "All")] + AVAIL)],
                           actions=[{"label": "Add equipment", "url": url_for("admin.equipment_new")}],
                           empty=("No equipment yet", "Add the gym's equipment to start tracking it."))


@bp.route("/equipment/new", methods=["GET", "POST"])
@admin_only
def equipment_new():
    fields, errors = _equip_fields(), {}
    if request.method == "POST":
        v = form_values(fields)
        if not v["name"]:
            errors["name"] = "Name is required."
        if not v["category"]:
            errors["category"] = "Category is required."
        if not errors:
            e = Equipment(code=next_code("EQ-", Equipment), name=v["name"], category=v["category"], location=v["location"],
                          availability=v["availability"], last_maintenance=parse_date(v["last_maintenance"]))
            db.session.add(e)
            db.session.commit()
            flash("Equipment added.", "success")
            return redirect(url_for("admin.equipment_detail", eid=e.id))
    return render_template("page_form.html", page_title="Add equipment", fields=fields, errors=errors,
                           submit_label="Add equipment", cancel_url=url_for("admin.equipment"))


@bp.route("/equipment/<int:eid>/edit", methods=["GET", "POST"])
@admin_only
def equipment_edit(eid):
    e = db.session.get(Equipment, eid) or abort(404)
    fields, errors = _equip_fields(), {}
    vals = {"name": e.name, "category": e.category or "", "location": e.location or "", "availability": e.availability,
            "last_maintenance": e.last_maintenance.isoformat() if e.last_maintenance else ""}
    for f in fields:
        f["value"] = vals[f["name"]]
    if request.method == "POST":
        v = form_values(fields)
        if not v["name"]:
            errors["name"] = "Name is required."
        if not errors:
            e.name, e.category, e.location, e.availability = v["name"], v["category"], v["location"], v["availability"]
            e.last_maintenance = parse_date(v["last_maintenance"])
            db.session.commit()
            flash("Equipment updated.", "success")
            return redirect(url_for("admin.equipment_detail", eid=e.id))
    return render_template("page_form.html", page_title=f"Edit {e.name}", fields=fields, errors=errors,
                           submit_label="Save changes", cancel_url=url_for("admin.equipment_detail", eid=e.id))


@bp.route("/equipment/<int:eid>")
@admin_only
def equipment_detail(eid):
    e = db.session.get(Equipment, eid) or abort(404)
    sections = [
        {"title": "Equipment details", "kv": [("Equipment ID", e.code), ("Name", e.name), ("Category", e.category or "—"),
                                             ("Location", e.location or "—"), ("Availability", badge(e.availability)),
                                             ("Last maintenance", fmt_d(e.last_maintenance))]},
        {"title": "Maintenance history",
         "table": {"columns": ["Report", "Issue", "Priority", "Reported", "Status"],
                   "rows": [[link(f"#{r.id}", url_for("admin.maintenance_detail", rid=r.id)), r.title, badge(r.priority),
                             fmt_d(r.created_at), badge(r.status)] for r in e.reports], "empty": "No maintenance reports for this equipment."}},
    ]
    return render_template("page_detail.html", page_title=e.name, heading=f"{e.name} · {e.code}", sections=sections,
                           back_url=url_for("admin.equipment"),
                           actions=[{"label": "Edit", "url": url_for("admin.equipment_edit", eid=e.id)},
                                    {"label": "Report issue", "url": url_for("admin.maintenance_new")}])


# =============================== maintenance ===============================
REPORT_STATUS = [("REPORTED", "Reported"), ("UNDER_REPAIR", "Under repair"), ("FIXED", "Fixed")]


@bp.route("/maintenance")
@admin_only
def maintenance():
    q, status, pr = request.args.get("q", "").strip().lower(), request.args.get("status", ""), request.args.get("priority", "")
    items = [r for r in MaintenanceReport.query.order_by(MaintenanceReport.id.desc()).all()
             if (not status or r.status == status) and (not pr or r.priority == pr)
             and (not q or q in f"{r.title} {r.equipment.name} {r.reported_by.name}".lower())]
    page = paginate(items)
    rows = [[f"#{r.id}", link(r.title, url_for("admin.maintenance_detail", rid=r.id)), r.equipment.name, badge(r.priority),
             r.reported_by.name, fmt_d(r.created_at), badge(r.status),
             actions(act("Open", url_for("admin.maintenance_detail", rid=r.id)))] for r in page.items]
    return render_template(
        "page_table.html", page_title="Maintenance Reports", page=page, rows=rows,
        columns=["Report", "Issue", "Equipment", "Priority", "Reported By", "Reported", "Status", "Actions"],
        filters=[_filter("q", "Search reports", "search"), _filter("status", "Status", "select", [("", "All")] + REPORT_STATUS),
                 _filter("priority", "Priority", "select", [("", "All")] + PRIORITIES)],
        actions=[{"label": "Report an issue", "url": url_for("admin.maintenance_new")}],
        empty=("No maintenance reports", "Nothing has been reported."))


@bp.route("/maintenance/new", methods=["GET", "POST"])
@admin_only
def maintenance_new():
    fields = [field("equipment_id", "Equipment", "select", required=True,
                    options=[("", "Select equipment…")] + [(e.id, f"{e.name} ({e.code})") for e in Equipment.query.order_by(Equipment.name)]),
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
            r = create_report(int(v["equipment_id"]), v["title"], v["description"], v["priority"], current_user)
            db.session.commit()
            flash("Issue reported.", "success")
            return redirect(url_for("admin.maintenance_detail", rid=r.id))
    return render_template("page_form.html", page_title="Report an equipment issue", fields=fields, errors=errors,
                           submit_label="Submit report", cancel_url=url_for("admin.maintenance"))


@bp.route("/maintenance/<int:rid>", methods=["GET", "POST"])
@admin_only
def maintenance_detail(rid):
    r = db.session.get(MaintenanceReport, rid) or abort(404)
    fields = [field("status", "Status", "select", options=REPORT_STATUS, value=r.status, required=True),
              field("resolution_notes", "Resolution / repair notes", "textarea", value=r.resolution_notes or "")]
    errors = {}
    if request.method == "POST":
        v = form_values(fields)
        if v["status"] not in dict(REPORT_STATUS):
            errors["status"] = "Choose a valid status."
        elif v["status"] == "FIXED" and not v["resolution_notes"]:
            errors["resolution_notes"] = "Describe how the issue was resolved."
        if not errors:
            r.status, r.resolution_notes = v["status"], v["resolution_notes"]
            eq = r.equipment
            if r.status == "FIXED":
                r.resolved_at = datetime.now()
                eq.last_maintenance = date.today()
            else:
                r.resolved_at = None
            if r.status == "UNDER_REPAIR":
                eq.availability = "UNDER_REPAIR"
            db.session.flush()
            if not eq.open_reports and eq.availability == "UNDER_REPAIR":
                eq.availability = "AVAILABLE"
            notify(r.reported_by_id, f"Issue update: {r.title}", f"Status is now {r.status.replace('_', ' ').title()}.", "maintenance")
            db.session.commit()
            flash("Report updated.", "success")
            return redirect(url_for("admin.maintenance_detail", rid=r.id))
    info = [("Equipment", f"{r.equipment.name} ({r.equipment.code})"), ("Issue", r.title), ("Description", r.description or "—"),
            ("Priority", badge(r.priority)), ("Reported by", r.reported_by.name), ("Reported", fmt_dt(r.created_at)),
            ("Resolved", fmt_dt(r.resolved_at))]
    return render_template("page_form.html", page_title=f"Report #{r.id}", fields=fields, errors=errors, info=info,
                           submit_label="Update status", cancel_url=url_for("admin.maintenance"))


# =============================== workouts (read-only overview) ===============================
@bp.route("/workouts")
@admin_only
def workouts():
    q = request.args.get("q", "").strip().lower()
    items = [w for w in WorkoutPlan.query.order_by(WorkoutPlan.id.desc()).all()
             if not q or q in f"{w.name} {w.member.user.name} {w.trainer.user.name}".lower()]
    page = paginate(items)
    rows = [[link(w.name, url_for("admin.workout_detail", wid=w.id)), w.member.user.name, w.trainer.user.name, w.difficulty.title(),
             f"{fmt_d(w.start_date)} – {fmt_d(w.end_date)}", progress(w.progress),
             actions(act("View", url_for("admin.workout_detail", wid=w.id)))] for w in page.items]
    return render_template("page_table.html", page_title="Workout Management", page=page, rows=rows,
                           columns=["Plan", "Member", "Trainer", "Difficulty", "Period", "Progress", "Actions"],
                           filters=[_filter("q", "Search plan, member or trainer", "search")],
                           empty=("No workout plans", "Trainers create plans for their assigned members."))


@bp.route("/workouts/<int:wid>")
@admin_only
def workout_detail(wid):
    from ..trainer import workout_context
    w = db.session.get(WorkoutPlan, wid) or abort(404)
    return render_template("workout_detail.html", page_title=w.name, back_url=url_for("admin.workouts"),
                           **workout_context(w, can_edit=False, can_mark=False))


# =============================== reports ===============================
@bp.route("/reports")
@admin_only
def reports():
    members = Member.query.all()
    st = [m.status for m in members]
    months = last_months(6)
    monthly = []
    for y, m in months:
        s, e = month_range(y, m)
        sd, ed = datetime.combine(s, datetime.min.time()), datetime.combine(e, datetime.min.time())
        rev = sum(p.amount for p in Payment.query.filter(Payment.status == "PAID", Payment.paid_at >= sd, Payment.paid_at < ed))
        monthly.append([s.strftime("%b %Y"), money(rev), Member.query.filter(Member.join_date >= s, Member.join_date < e).count(),
                        Attendance.query.filter(Attendance.entry_time >= sd, Attendance.entry_time < ed).count()])
    plan_rows = []
    for p in Plan.query.all():
        n = Membership.query.filter_by(plan_id=p.id).count()
        plan_rows.append([p.name, money(p.price), n, badge("ACTIVE" if p.active else "INACTIVE")])
    eq = Equipment.query.all()
    return render_template(
        "admin/reports.html", page_title="Reports",
        stats=[("Members", len(members), "bi-people", ""), ("Active", st.count("ACTIVE") + st.count("EXPIRING_SOON"), "bi-person-check", "success"),
               ("Expired", st.count("EXPIRED"), "bi-person-x", "error"),
               ("Total revenue", money(sum(p.amount for p in Payment.query.filter_by(status="PAID"))), "bi-currency-rupee", "success")],
        monthly=monthly, plan_rows=plan_rows,
        equip_rows=[[label, sum(1 for e in eq if e.availability == k)] for k, label in AVAIL])


@bp.route("/profile", methods=["GET", "POST"])
@admin_only
def profile():
    return profile_page()
