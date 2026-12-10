"""Public landing page routes for GYMORA.

These routes serve the marketing landing page and are completely isolated from
the existing dashboard/auth blueprints. No existing files are modified.
"""
from datetime import datetime, timezone
import json
import re
import urllib.request

from flask import Blueprint, current_app, jsonify, render_template, request

from ..models import Plan, Trainer

bp = Blueprint("landing", __name__, url_prefix="/landing")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@bp.route("/")
def index():
    """Home landing page with all sections."""
    plans = []
    trainers = []
    try:
        plans = Plan.query.filter_by(active=True).order_by(Plan.price.asc()).all()
    except Exception:
        plans = []
    try:
        trainers = Trainer.query.filter_by(status="ACTIVE").all()
    except Exception:
        trainers = []
    return render_template("landing/index.html", plans=plans, trainers=trainers)


@bp.route("/about")
def about():
    """About GYMORA page."""
    return render_template("landing/about.html")


@bp.route("/plans")
def plans():
    """Membership plans page."""
    plans = []
    try:
        plans = Plan.query.filter_by(active=True).order_by(Plan.price.asc()).all()
    except Exception:
        plans = []
    return render_template("landing/plans.html", plans=plans)


@bp.route("/trainers")
def trainers_list():
    """Trainers page."""
    trainers = []
    try:
        trainers = Trainer.query.filter_by(status="ACTIVE").all()
    except Exception:
        trainers = []
    return render_template("landing/trainers.html", trainers=trainers)


def _append_to_google_sheet(name: str, sender_email: str, message_body: str) -> None:
    """Forward a landing page contact form submission to a Google Sheet webhook."""
    webhook_url = (current_app.config.get("GOOGLE_SHEET_WEBHOOK_URL") or "").strip()
    if not webhook_url:
        raise RuntimeError("Google Sheet webhook is not configured (set GOOGLE_SHEET_WEBHOOK_URL in .env).")
    if "YOUR_DEPLOYMENT_ID" in webhook_url or "your-deployment-id" in webhook_url:
        raise RuntimeError(
            "GOOGLE_SHEET_WEBHOOK_URL still has the placeholder ID. Replace it in instance/.env with your deployed Apps Script Web app URL."
        )
    if not webhook_url.startswith("https://"):
        raise ValueError("GOOGLE_SHEET_WEBHOOK_URL must use https://.")

    payload = json.dumps({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "name": name,
        "email": sender_email,
        "message": message_body,
    }).encode("utf-8")

    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        if resp.status >= 400:
            raise RuntimeError(f"Google Sheet webhook returned HTTP {resp.status}.")


@bp.route("/contact", methods=["POST"])
def contact():
    """Accept contact form submissions and save them to Google Sheets."""
    data = request.get_json(silent=True) or request.form
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip()
    message_body = (data.get("message") or "").strip()

    if not name or not email or not message_body:
        return jsonify(ok=False, error="Please fill in your name, email, and message."), 400
    if not _EMAIL_RE.match(email):
        return jsonify(ok=False, error="Please enter a valid email address."), 400
    if len(message_body) > 5000:
        return jsonify(ok=False, error="Message is too long (max 5000 characters)."), 400

    try:
        _append_to_google_sheet(name, email, message_body)
    except RuntimeError as exc:
        current_app.logger.warning("Contact form not saved to Google Sheet: %s", exc)
        return jsonify(
            ok=False,
            error="Google Sheet integration is not configured yet. Please set GOOGLE_SHEET_WEBHOOK_URL in .env.",
        ), 503
    except Exception as exc:
        current_app.logger.exception("Failed to save contact form to Google Sheet: %s", exc)
        return jsonify(ok=False, error="Could not send your message right now. Please try again later."), 500

    return jsonify(ok=True, message="Thank you! Your message has been saved."), 200
