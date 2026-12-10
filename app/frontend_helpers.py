"""Frontend helpers for GYMORA templates.

Register once in the Flask app factory:

    from .frontend_helpers import register_frontend
    register_frontend(app)

Nothing here touches models or business logic. The role-based navigation below
lists *endpoint names the frontend expects*. They are placeholders until they are
confirmed against the real Flask routes (see docs/ENDPOINTS.md). Any endpoint that
does not exist yet is rendered as a disabled "Pending" link instead of a dead button.
"""
from flask import url_for
from werkzeug.routing import BuildError

NAV = {
    "admin": [
        ("Dashboard", "bi-speedometer2", "admin.dashboard"),
        ("Members", "bi-people", "admin.members"),
        ("Trainers", "bi-person-badge", "admin.trainers"),
        ("Membership Plans", "bi-card-list", "admin.plans"),
        ("Membership Tracking", "bi-hourglass-split", "admin.membership_tracking"),
        ("Payments", "bi-credit-card", "admin.payments"),
        ("QR Scanner", "bi-qr-code-scan", "admin.qr_scanner"),
        ("Attendance", "bi-calendar-check", "admin.attendance"),
        ("Equipment Management", "bi-tools", "admin.equipment"),
        ("Maintenance Reports", "bi-wrench-adjustable", "admin.maintenance"),
        ("Workout Management", "bi-activity", "admin.workouts"),
        ("Reports", "bi-bar-chart-line", "admin.reports"),
        ("Profile", "bi-person-circle", "admin.profile"),
    ],
    "trainer": [
        ("Dashboard", "bi-speedometer2", "trainer.dashboard"),
        ("My Members", "bi-people", "trainer.members"),
        ("Workout Plans", "bi-journal-text", "trainer.workout_plans"),
        ("Assign Workout", "bi-clipboard-plus", "trainer.assign_workout"),
        ("Workout Progress", "bi-graph-up-arrow", "trainer.progress_page"),
        ("Profile", "bi-person-circle", "trainer.profile"),
    ],
    "member": [
        ("Dashboard", "bi-speedometer2", "member.dashboard"),
        ("My Profile", "bi-person-circle", "member.profile"),
        ("My Membership", "bi-card-checklist", "member.membership"),
        ("My QR Code", "bi-qr-code", "member.qr_code"),
        ("My Attendance", "bi-calendar-check", "member.attendance"),
        ("My Workout Plan", "bi-activity", "member.workout"),
        ("Payment History", "bi-receipt", "member.payments"),
        ("Equipment Issue Report", "bi-exclamation-octagon", "member.equipment_issue"),
        ("Notifications", "bi-bell", "member.notifications"),
    ],
}


def safe_url(endpoint, **values):
    """Return the URL for an endpoint, or None if the backend does not define it yet."""
    try:
        return url_for(endpoint, **values)
    except BuildError:
        return None


def nav_for(role):
    """Navigation items for a role, with resolved URLs (None = backend endpoint missing)."""
    return [
        {"label": label, "icon": icon, "endpoint": ep, "url": safe_url(ep)}
        for label, icon, ep in NAV.get((role or "").lower(), [])
    ]


def register_frontend(app):
    app.jinja_env.globals.update(safe_url=safe_url, nav_for=nav_for)
