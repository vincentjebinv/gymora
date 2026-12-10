"""Cross-role pieces: notifications API, profile page, workout detail, equipment reports."""
from datetime import date

from flask import Blueprint, jsonify, render_template, request, flash, redirect, url_for
from flask_login import current_user, login_required

from ..models import Notification, db
from ..utils import field, form_values

bp = Blueprint("core", __name__)


@bp.post("/api/notifications/<int:nid>/read")
@login_required
def api_read(nid):
    n = Notification.query.filter_by(id=nid, user_id=current_user.id).first_or_404()
    n.is_read = True
    db.session.commit()
    unread = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    return jsonify(ok=True, unread=unread)


@bp.post("/api/notifications/read-all")
@login_required
def api_read_all():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    return jsonify(ok=True, unread=0)


def profile_page(title="My profile"):
    """Shared profile editor: name, phone, optional password change. Role extras for trainers."""
    u = current_user
    fields = [
        field("name", "Full name", required=True, value=u.name),
        field("email", "Email", "email", value=u.email, readonly=True, hint="Email can only be changed by an administrator."),
        field("phone", "Phone", "tel", value=u.phone or ""),
    ]
    if u.role == "trainer" and u.trainer:
        fields += [field("specialization", "Specialization", value=u.trainer.specialization or ""),
                   field("availability", "Availability", value=u.trainer.availability or "",
                         hint="e.g. Mon-Sat 6am-12pm")]
    fields += [field("current_password", "Current password", "password", hint="Only needed to change your password"),
               field("new_password", "New password", "password", hint="At least 8 characters")]
    errors = {}
    if request.method == "POST":
        v = form_values(fields)
        v["email"] = u.email
        if not v["name"]:
            errors["name"] = "Name is required."
        if v["new_password"]:
            if not u.check_password(v["current_password"]):
                errors["current_password"] = "Current password is incorrect."
            elif len(v["new_password"]) < 8:
                errors["new_password"] = "Password must be at least 8 characters."
        if not errors:
            u.name, u.phone = v["name"], v["phone"]
            if u.role == "trainer" and u.trainer:
                u.trainer.specialization = v.get("specialization")
                u.trainer.availability = v.get("availability")
            if v["new_password"]:
                u.set_password(v["new_password"])
            db.session.commit()
            flash("Profile updated.", "success")
            return redirect(request.path)
        for f in fields:
            if f["name"] == "email":
                f["value"] = u.email
    return render_template("page_form.html", page_title=title, fields=fields, errors=errors,
                           submit_label="Save changes", cancel_url=url_for(f"{u.role}.dashboard"))


def notifications_page():
    items = (Notification.query.filter_by(user_id=current_user.id)
             .order_by(Notification.created_at.desc()).limit(100).all())
    return render_template("notifications.html", page_title="Notifications", items=items)


@bp.route("/notifications")
@login_required
def notifications():
    return notifications_page()
