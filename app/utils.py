"""Shared helpers: access control, notifications, payment/membership rules, view helpers."""
from datetime import date, datetime, timedelta
from functools import wraps

from flask import abort, request
from flask_login import current_user, login_required
from sqlalchemy import func

from .models import (Member, Membership, Notification, Payment, User, db,
                     MaintenanceReport, Equipment)

METHODS = [("CASH", "Cash"), ("UPI", "UPI"), ("CARD", "Card (at desk)"), ("BANK", "Bank transfer")]
PRIORITIES = [("LOW", "Low"), ("MEDIUM", "Medium"), ("HIGH", "High")]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


# ---------- access control ----------
def role_required(*roles):
    """Backend authorization: login required and role must match, else 403."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **k):
            if current_user.role not in roles or not current_user.active:
                abort(403)
            if current_user.role == "trainer" and not (current_user.trainer and current_user.trainer.status == "ACTIVE"):
                abort(403)  # pending, rejected or inactive trainers are cut off immediately
            return fn(*a, **k)
        return login_required(wrapper)
    return deco


# ---------- formatting ----------
def fmt_d(d):
    if d is None:
        return "—"
    return d.strftime("%d %b %Y")


def fmt_dt(d):
    return "—" if d is None else d.strftime("%d %b %Y, %I:%M %p")


def fmt_t(d):
    return "—" if d is None else d.strftime("%I:%M %p")


def money(v):
    return "₹{:,.0f}".format(v or 0)


def parse_date(s):
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


# ---------- table cell builders (rendered by components/cells.html) ----------
def badge(status):
    return {"badge": status}


def link(text, url):
    return {"link": (text, url)}


def act(label, url, post=False, confirm=None, danger=False):
    return {"label": label, "url": url, "post": post, "confirm": confirm, "danger": danger}


def actions(*items):
    return {"actions": [i for i in items if i]}


def progress(pct):
    return {"progress": pct}


def field(name, label, type="text", **kw):
    return dict(name=name, label=label, type=type, **kw)


def form_values(fields):
    """Copy submitted form data into the field specs (so the form re-renders with what was typed)."""
    for f in fields:
        if f["type"] == "checkgroup":
            f["value"] = request.form.getlist(f["name"])
        elif f["type"] == "checkbox":
            f["value"] = f["name"] in request.form
        elif f["type"] == "password":
            f["value"] = request.form.get(f["name"], "")
        else:
            f["value"] = request.form.get(f["name"], "").strip()
    return {f["name"]: f["value"] for f in fields}


# ---------- pagination over python lists ----------
class Page:
    def __init__(self, items, page, per_page):
        self.total = len(items)
        self.per_page = per_page
        self.pages = max(1, -(-self.total // per_page))
        self.page = min(max(1, page), self.pages)
        start = (self.page - 1) * per_page
        self.items = items[start:start + per_page]
        self.has_prev = self.page > 1
        self.has_next = self.page < self.pages


def paginate(items, per_page=10):
    return Page(items, request.args.get("page", 1, type=int) or 1, per_page)


# ---------- codes ----------
def next_code(prefix, model):
    mx = db.session.query(func.max(model.id)).scalar() or 0
    return f"{prefix}{mx + 1:04d}"


# ---------- notifications ----------
def notify(user_id, title, message="", kind="info", url=None, key=None):
    db.session.add(Notification(user_id=user_id, title=title, message=message, kind=kind, url=url, key=key))


def notify_admins(title, message="", kind="info", url=None):
    for u in User.query.filter_by(role="admin", active=True).all():
        notify(u.id, title, message, kind, url)


def ensure_expiry_notification(member):
    """Create (once per membership) an expiring/expired alert for the member."""
    ms = member.current_membership
    if not ms or ms.suspended:
        return
    days = (ms.end_date - date.today()).days
    if days < 0:
        key, title = f"expired:{ms.id}", "Your membership has expired"
        msg = f"Your membership ended on {fmt_d(ms.end_date)}. Renew to keep using the gym."
    elif days <= 7:
        key, title = f"expiring:{ms.id}", "Your membership is expiring soon"
        msg = f"Your membership ends on {fmt_d(ms.end_date)} ({days} day(s) left)."
    else:
        return
    if not Notification.query.filter_by(user_id=member.user_id, key=key).first():
        notify(member.user_id, title, msg, "expiry", key=key)
        db.session.commit()


# ---------- payment / membership rules (all state changes happen here, on the backend) ----------
def apply_payment(payment, verifier):
    """Mark a payment PAID (verified by `verifier`) and create the membership it bought. Idempotent."""
    if payment.applied:
        return None
    member, plan = payment.member, payment.plan
    cur = member.current_membership
    today = date.today()
    if cur and not cur.suspended and cur.end_date >= today:
        start = cur.end_date + timedelta(days=1)  # renewing early: extend after the current term
    else:
        start = today
    ms = Membership(member_id=member.id, plan_id=plan.id, start_date=start,
                    end_date=start + timedelta(days=plan.duration_days - 1), payment=payment)
    payment.status = "PAID"
    payment.paid_at = datetime.now()
    payment.verified_by_id = verifier.id
    payment.applied = True
    db.session.add(ms)
    notify(member.user_id, "Payment verified – membership renewed",
           f"{plan.name} is active until {fmt_d(ms.end_date)}.", "payment")
    return ms


def create_report(equipment_id, title, description, priority, user):
    eq = db.session.get(Equipment, equipment_id)
    if not eq:
        return None
    r = MaintenanceReport(equipment_id=eq.id, title=title, description=description,
                          priority=priority if priority in ("LOW", "MEDIUM", "HIGH") else "MEDIUM",
                          reported_by_id=user.id)
    db.session.add(r)
    db.session.flush()
    notify_admins("New equipment issue", f"{eq.name}: {title}", "maintenance",
                  f"/admin/maintenance/{r.id}")
    return r


# ---------- date helpers for charts ----------
def last_months(n=6):
    y, m = date.today().year, date.today().month
    out = []
    for _ in range(n):
        out.append((y, m))
        m -= 1
        if m == 0:
            m, y = 12, y - 1
    return list(reversed(out))


def month_range(y, m):
    start = date(y, m, 1)
    end = date(y + (m == 12), (m % 12) + 1, 1)
    return start, end
