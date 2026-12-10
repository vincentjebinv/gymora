import time
from urllib.parse import urlparse

from flask import (Blueprint, current_app, flash, redirect, render_template,
                   request, url_for)
from flask_login import current_user, login_required, login_user, logout_user

from ..models import Member, Trainer, User, db
from ..utils import field, form_values, next_code, notify_admins

bp = Blueprint("auth", __name__)

# One login page per role. The role of the account must match the page it signs in on.
PORTALS = {
    "member": dict(label="Member", login="auth.login", register="auth.register",
                   blurb="Track your membership, workouts and attendance."),
    "trainer": dict(label="Trainer", login="auth.trainer_login", register="auth.trainer_register",
                    blurb="Manage your members and their workout plans."),
    "admin": dict(label="Owner", login="auth.admin_login", register="auth.admin_register",
                  blurb="Run the gym: members, payments, equipment and reports."),
}

MAX_FAILS, FAIL_WINDOW = 5, 600  # 5 wrong passwords per 10 minutes, per email + address
_fails = {}


def _safe_next(target):
    """Only follow same-site relative redirects."""
    if not target:
        return None
    p = urlparse(target)
    return target if not p.netloc and not p.scheme and target.startswith("/") and not target.startswith("//") else None


def _recent_fails(key):
    now = time.time()
    hits = [t for t in _fails.get(key, []) if now - t < FAIL_WINDOW]
    if hits:
        _fails[key] = hits
    else:
        _fails.pop(key, None)
    return hits


def _owner_exists():
    return User.query.filter_by(role="admin").first() is not None


def register_allowed(portal):
    if portal == "member":
        return current_app.config["REGISTRATION_ENABLED"]
    if portal == "trainer":
        return current_app.config["TRAINER_REGISTRATION_ENABLED"]
    return not _owner_exists()  # owner can only be created once, at first-time setup


def _tabs(active):
    return [dict(label=c["label"], url=url_for(c["login"]), active=(k == active)) for k, c in PORTALS.items()]


def _blocked_reason(user, portal):
    """Why this (password-verified) account cannot use this login page, or None."""
    if user.role != portal:
        other = PORTALS[user.role]["label"]
        return f"This is a {other.lower()} account. Please use the {other} login page."
    if not user.active:
        return "This account is disabled. Contact the gym owner."
    if user.role == "trainer":
        status = user.trainer.status if user.trainer else "INACTIVE"
        if status == "PENDING":
            return "Your trainer account is waiting for the owner's approval. You can sign in once it is approved."
        if status == "REJECTED":
            return "Your trainer application was not approved. Contact the gym owner."
        if status != "ACTIVE":
            return "Your trainer account is inactive. Contact the gym owner."
    return None


def _login(portal):
    if current_user.is_authenticated:
        return redirect(url_for(f"{current_user.role}.dashboard"))
    cfg = PORTALS[portal]
    ctx = dict(portal=portal, portal_label=cfg["label"], portal_blurb=cfg["blurb"], portals=_tabs(portal),
               register_url=url_for(cfg["register"]) if register_allowed(portal) else None,
               register_text="Set up the owner account" if portal == "admin" else None,
               supports_remember_me=True)
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        key = f"{request.remote_addr}|{email}"
        if len(_recent_fails(key)) >= MAX_FAILS:
            flash("Too many failed attempts. Please wait 10 minutes and try again.", "error")
            return render_template("auth/login.html", form_email=email, **ctx), 429
        user = User.query.filter_by(email=email).first()
        if not (user and user.check_password(request.form.get("password", ""))):
            _fails.setdefault(key, []).append(time.time())
            flash("Incorrect email or password.", "error")
            return render_template("auth/login.html", form_email=email, **ctx), 401
        reason = _blocked_reason(user, portal)  # only revealed after the password was correct
        if reason:
            flash(reason, "error")
            return render_template("auth/login.html", form_email=email, **ctx), 403
        _fails.pop(key, None)
        login_user(user, remember=bool(request.form.get("remember")))
        return redirect(_safe_next(request.form.get("next")) or url_for(f"{user.role}.dashboard"))
    return render_template("auth/login.html", **ctx)


@bp.route("/login", methods=["GET", "POST"])
def login():
    return _login("member")


@bp.route("/trainer/login", methods=["GET", "POST"])
def trainer_login():
    return _login("trainer")


@bp.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    return _login("admin")


@bp.route("/logout", methods=["POST", "GET"])
@login_required
def logout():
    portal = current_user.role
    logout_user()
    flash("You have been signed out.", "success")
    return redirect(url_for(PORTALS[portal]["login"]))


# ----------------------------- registration -----------------------------
def _account_fields(extra=(), phone_required=False):
    return ([field("name", "Full name", required=True), field("email", "Email", "email", required=True),
             field("phone", "Phone", "tel", required=phone_required)] + list(extra) +
            [field("password", "Password", "password", required=True, hint="At least 8 characters"),
             field("confirm_password", "Confirm password", "password", required=True)])


def _check_account(v, errors, phone_required=False):
    email = v["email"].lower()
    if not v["name"]:
        errors["name"] = "Name is required."
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        errors["email"] = "Enter a valid email address."
    elif User.query.filter_by(email=email).first():
        errors["email"] = "An account with this email already exists."
    if phone_required and not v["phone"]:
        errors["phone"] = "Phone number is required."
    if len(v["password"]) < 8:
        errors["password"] = "Password must be at least 8 characters."
    elif v["password"] != v["confirm_password"]:
        errors["confirm_password"] = "Passwords do not match."
    return email


def _register_page(portal, fields, errors, title, subtitle, submit):
    return render_template("auth/register.html", fields=fields, errors=errors, reg_title=title, reg_subtitle=subtitle,
                           submit_label=submit, login_url=url_for(PORTALS[portal]["login"]),
                           portal_label=PORTALS[portal]["label"])


@bp.route("/register", methods=["GET", "POST"])
def register():
    if not register_allowed("member"):
        return redirect(url_for("auth.login"))
    fields, errors = _account_fields(), {}
    if request.method == "POST":
        v = form_values(fields)
        email = _check_account(v, errors)
        if not errors:
            u = User(name=v["name"], email=email, phone=v["phone"], role="member")
            u.set_password(v["password"])
            db.session.add(u)
            db.session.flush()
            db.session.add(Member(user_id=u.id, code=next_code("FT-M", Member)))
            db.session.commit()
            flash("Account created. Sign in to continue. Visit the front desk to activate a plan.", "success")
            return redirect(url_for("auth.login"))
    return _register_page("member", fields, errors, "Create your account",
                          "Join as a member. The front desk will activate your plan after payment.", "Create account")


@bp.route("/trainer/register", methods=["GET", "POST"])
def trainer_register():
    if not register_allowed("trainer"):
        flash("Trainer registration is closed. Ask the gym owner to add you.", "warning")
        return redirect(url_for("auth.trainer_login"))
    fields = _account_fields([field("specialization", "Specialization", required=True, hint="e.g. Strength training, Yoga"),
                              field("availability", "Availability", hint="e.g. Mon-Sat 6am-12pm")], phone_required=True)
    errors = {}
    if request.method == "POST":
        v = form_values(fields)
        email = _check_account(v, errors, phone_required=True)
        if not v["specialization"]:
            errors["specialization"] = "Tell us what you specialize in."
        if not errors:
            u = User(name=v["name"], email=email, phone=v["phone"], role="trainer")
            u.set_password(v["password"])
            db.session.add(u)
            db.session.flush()
            t = Trainer(user_id=u.id, code=next_code("FT-T", Trainer), specialization=v["specialization"],
                        availability=v["availability"], status="PENDING")
            db.session.add(t)
            db.session.flush()
            notify_admins("New trainer application", f"{u.name} ({t.specialization}) wants to join as a trainer.",
                          "membership", url_for("admin.trainers", status="PENDING"))
            db.session.commit()
            flash("Application submitted. You can sign in once the gym owner approves your account.", "success")
            return redirect(url_for("auth.trainer_login"))
    return _register_page("trainer", fields, errors, "Apply as a trainer",
                          "The gym owner reviews every application before you can sign in.", "Submit application")


@bp.route("/admin/register", methods=["GET", "POST"])
def admin_register():
    """First-time setup only: creates the owner account while no owner exists."""
    if not register_allowed("admin"):
        flash("An owner account already exists. Sign in, or ask the owner for access.", "warning")
        return redirect(url_for("auth.admin_login"))
    fields, errors = _account_fields(), {}
    if request.method == "POST":
        v = form_values(fields)
        email = _check_account(v, errors)
        if not errors and _owner_exists():  # someone else finished setup a moment ago
            return redirect(url_for("auth.admin_register"))
        if not errors:
            u = User(name=v["name"], email=email, phone=v["phone"], role="admin")
            u.set_password(v["password"])
            db.session.add(u)
            db.session.commit()
            login_user(u)
            flash("Owner account created. Welcome to GYMORA!", "success")
            return redirect(url_for("admin.dashboard"))
    return _register_page("admin", fields, errors, "Set up the owner account",
                          "First-time setup. This page closes as soon as the owner account exists.", "Create owner account")
