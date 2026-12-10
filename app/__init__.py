from datetime import date, datetime

from flask import Flask, jsonify, redirect, render_template, request, url_for
from flask_login import LoginManager, current_user
from flask_wtf.csrf import CSRFProtect

from .config import Config, engine_options
from .frontend_helpers import register_frontend
from .models import Notification, User, db
from .utils import fmt_d, fmt_dt, fmt_t, money

csrf = CSRFProtect()
login_manager = LoginManager()
login_manager.login_view = "auth.login"


@login_manager.user_loader
def load_user(uid):
    return db.session.get(User, int(uid))


@login_manager.unauthorized_handler
def unauthorized():
    if request.path.startswith("/api/") or "/api/" in request.path:
        return jsonify(message="Please sign in."), 401
    if request.path.startswith("/admin"):
        endpoint = "auth.admin_login"
    elif request.path.startswith("/trainer"):
        endpoint = "auth.trainer_login"
    else:
        endpoint = "auth.login"
    return redirect(url_for(endpoint, next=request.path))


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if config:
        app.config.update(config)
    provided = app.config.get("SQLALCHEMY_ENGINE_OPTIONS") or {}
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {**engine_options(app.config["SQLALCHEMY_DATABASE_URI"]),
                                               **provided}

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)
    register_frontend(app)
    app.jinja_env.filters.update(fmtd=fmt_d, fmtdt=fmt_dt, fmtt=fmt_t, money=money)

    from .auth import bp as auth_bp
    from .admin import bp as admin_bp
    from .trainer import bp as trainer_bp
    from .member import bp as member_bp
    from .core import bp as core_bp
    from .landing import bp as landing_bp
    for b in (landing_bp, auth_bp, admin_bp, trainer_bp, member_bp, core_bp):
        app.register_blueprint(b)

    @app.context_processor
    def inject_notifications():
        if current_user.is_authenticated:
            q = Notification.query.filter_by(user_id=current_user.id)
            return dict(
                notifications=q.order_by(Notification.created_at.desc()).limit(6).all(),
                unread_notifications=q.filter_by(is_read=False).count(),
                today=date.today(),
            )
        return dict(today=date.today())

    @app.route("/")
    def index():
        if current_user.is_authenticated:
            return redirect(url_for(f"{current_user.role}.dashboard"))
        return redirect(url_for("landing.index"))

    for code in (403, 404, 500):
        app.register_error_handler(code, lambda e, c=code: (render_template(f"errors/{c}.html"), c))

    with app.app_context():
        try:
            db.create_all()
        except Exception as exc:  # pragma: no cover - database unavailable at startup
            app.logger.warning("Database unavailable on startup: %s", exc)
    return app
