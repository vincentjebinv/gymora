import secrets
from datetime import date, datetime

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


def new_token():
    return secrets.token_urlsafe(32)


def membership_status(ms, today=None, soon_days=7):
    """ACTIVE / EXPIRING_SOON / EXPIRED / SUSPENDED / NONE, derived from dates (never stored)."""
    if ms is None:
        return "NONE"
    if ms.suspended:
        return "SUSPENDED"
    today = today or date.today()
    if ms.end_date < today:
        return "EXPIRED"
    if (ms.end_date - today).days <= soon_days:
        return "EXPIRING_SOON"
    return "ACTIVE"


class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # admin / trainer / member
    phone = db.Column(db.String(20))
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)

    @property
    def is_active(self):  # Flask-Login hook
        return self.active

    def set_password(self, pw):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw):
        return check_password_hash(self.password_hash, pw)


class Trainer(db.Model):
    __tablename__ = "trainers"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    code = db.Column(db.String(20), unique=True, nullable=False)
    specialization = db.Column(db.String(120))
    availability = db.Column(db.String(120))
    status = db.Column(db.String(20), default="ACTIVE")
    user = db.relationship("User", backref=db.backref("trainer", uselist=False))


class Member(db.Model):
    __tablename__ = "members"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    code = db.Column(db.String(20), unique=True, nullable=False)
    trainer_id = db.Column(db.Integer, db.ForeignKey("trainers.id"))
    trainer_assigned_at = db.Column(db.Date)
    join_date = db.Column(db.Date, default=date.today)
    qr_token = db.Column(db.String(64), unique=True, default=new_token, nullable=False)
    user = db.relationship("User", backref=db.backref("member", uselist=False))
    trainer = db.relationship("Trainer", backref="members")

    @property
    def current_membership(self):
        return (Membership.query.filter_by(member_id=self.id)
                .order_by(Membership.end_date.desc(), Membership.id.desc()).first())

    @property
    def status(self):
        return membership_status(self.current_membership)

    @property
    def remaining_days(self):
        ms = self.current_membership
        return None if ms is None else (ms.end_date - date.today()).days

    def rotate_qr(self):
        self.qr_token = new_token()


class Plan(db.Model):
    __tablename__ = "plans"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    duration_days = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Float, nullable=False)
    description = db.Column(db.Text)
    features = db.Column(db.Text)  # one per line
    active = db.Column(db.Boolean, default=True)

    @property
    def feature_list(self):
        return [l.strip() for l in (self.features or "").splitlines() if l.strip()]


class Payment(db.Model):
    __tablename__ = "payments"
    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("members.id"), nullable=False)
    plan_id = db.Column(db.Integer, db.ForeignKey("plans.id"), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    method = db.Column(db.String(30))
    reference = db.Column(db.String(80))  # receipt / UPI / transaction reference
    status = db.Column(db.String(20), default="PENDING")  # PENDING / PAID / FAILED
    created_at = db.Column(db.DateTime, default=datetime.now)
    paid_at = db.Column(db.DateTime)
    verified_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    applied = db.Column(db.Boolean, default=False)  # membership created from this payment
    member = db.relationship("Member", backref="payments")
    plan = db.relationship("Plan")
    verified_by = db.relationship("User")


class Membership(db.Model):
    __tablename__ = "memberships"
    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("members.id"), nullable=False)
    plan_id = db.Column(db.Integer, db.ForeignKey("plans.id"), nullable=False)
    payment_id = db.Column(db.Integer, db.ForeignKey("payments.id"))
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    suspended = db.Column(db.Boolean, default=False)
    member = db.relationship("Member", backref="memberships")
    plan = db.relationship("Plan")
    payment = db.relationship("Payment")


class Attendance(db.Model):
    __tablename__ = "attendance"
    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("members.id"), nullable=False)
    entry_time = db.Column(db.DateTime, nullable=False, default=datetime.now)
    exit_time = db.Column(db.DateTime)
    member = db.relationship("Member", backref="attendance")

    @property
    def status(self):
        return "INSIDE" if self.exit_time is None else "COMPLETED"


class Equipment(db.Model):
    __tablename__ = "equipment"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(60))
    location = db.Column(db.String(80))
    availability = db.Column(db.String(20), default="AVAILABLE")  # AVAILABLE / UNDER_REPAIR / UNAVAILABLE
    last_maintenance = db.Column(db.Date)

    @property
    def open_reports(self):
        return [r for r in self.reports if r.status != "FIXED"]


class MaintenanceReport(db.Model):
    __tablename__ = "maintenance_reports"
    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey("equipment.id"), nullable=False)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    priority = db.Column(db.String(10), default="MEDIUM")  # LOW / MEDIUM / HIGH
    status = db.Column(db.String(20), default="REPORTED")  # REPORTED / UNDER_REPAIR / FIXED
    reported_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    resolved_at = db.Column(db.DateTime)
    resolution_notes = db.Column(db.Text)
    equipment = db.relationship("Equipment", backref=db.backref("reports", order_by="MaintenanceReport.id.desc()"))
    reported_by = db.relationship("User")


class WorkoutPlan(db.Model):
    __tablename__ = "workout_plans"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    member_id = db.Column(db.Integer, db.ForeignKey("members.id"), nullable=False)
    trainer_id = db.Column(db.Integer, db.ForeignKey("trainers.id"), nullable=False)
    description = db.Column(db.Text)
    start_date = db.Column(db.Date)
    end_date = db.Column(db.Date)
    difficulty = db.Column(db.String(20), default="BEGINNER")
    schedule = db.Column(db.String(60))  # "Mon,Wed,Fri"
    created_at = db.Column(db.DateTime, default=datetime.now)
    member = db.relationship("Member", backref="workout_plans")
    trainer = db.relationship("Trainer", backref="workout_plans")
    exercises = db.relationship("Exercise", backref="plan", cascade="all, delete-orphan",
                                order_by="Exercise.id")

    @property
    def total(self):
        return len(self.exercises)

    @property
    def done(self):
        return sum(1 for e in self.exercises if e.completed_at)

    @property
    def progress(self):
        return int(round(100 * self.done / self.total)) if self.total else 0

    @property
    def is_active(self):
        return self.end_date is None or self.end_date >= date.today()


class Exercise(db.Model):
    __tablename__ = "exercises"
    id = db.Column(db.Integer, primary_key=True)
    plan_id = db.Column(db.Integer, db.ForeignKey("workout_plans.id"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    muscle = db.Column(db.String(60))
    sets = db.Column(db.Integer)
    reps = db.Column(db.Integer)
    duration_min = db.Column(db.Integer)
    rest_sec = db.Column(db.Integer)
    instructions = db.Column(db.Text)
    day = db.Column(db.String(10), default="Any")
    completed_at = db.Column(db.DateTime)


class Notification(db.Model):
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text)
    kind = db.Column(db.String(30), default="info")
    url = db.Column(db.String(200))
    key = db.Column(db.String(80))  # de-duplication key for generated alerts
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
