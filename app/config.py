import os

from sqlalchemy.engine import URL

BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))


def load_env_file(path=os.path.join(BASE_DIR, "instance", ".env")):
    """Tiny .env reader (no extra package). Lines are KEY=VALUE. Real environment variables win."""
    if not os.path.exists(path):
        path = os.path.join(BASE_DIR, ".env")  # fall back to root-level .env if present
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value)


def database_uri():
    """DATABASE_URL > SUPABASE_DB_* > MYSQL_* settings (from .env) > local SQLite file.
    The SUPABASE_DB_* and MYSQL_* URLs are built with SQLAlchemy's URL object, so passwords
    with @ # / : % need no encoding."""
    if os.environ.get("DATABASE_URL"):
        uri = os.environ["DATABASE_URL"]
        # Supabase hands out "postgresql://..." which would default to psycopg2; use psycopg3.
        if uri.startswith(("postgres://", "postgresql://")):
            uri = "postgresql+psycopg" + uri[uri.index("://"):]
        return uri
    if os.environ.get("SUPABASE_DB_PASSWORD"):
        return URL.create(
            "postgresql+psycopg",
            username=os.environ.get("SUPABASE_DB_USER", "postgres"),
            password=os.environ["SUPABASE_DB_PASSWORD"],
            host=os.environ["SUPABASE_DB_HOST"],
            port=int(os.environ.get("SUPABASE_DB_PORT", "5432")),
            database=os.environ.get("SUPABASE_DB_NAME", "postgres"),
            query={"sslmode": "require"},
        ).render_as_string(hide_password=False)
    if os.environ.get("MYSQL_DATABASE"):
        return URL.create(
            "mysql+pymysql",
            username=os.environ.get("MYSQL_USER", "root"),
            password=os.environ.get("MYSQL_PASSWORD") or None,
            host=os.environ.get("MYSQL_HOST", "localhost"),
            port=int(os.environ.get("MYSQL_PORT", "3306")),
            database=os.environ["MYSQL_DATABASE"],
            query={"charset": "utf8mb4"},
        ).render_as_string(hide_password=False)
    return "sqlite:///" + os.path.join(BASE_DIR, "instance", "gymora.db")


def engine_options(uri):
    """Connection-pool settings for Postgres only (SQLite rejects pool_size/max_overflow)."""
    if not uri.startswith("postgresql"):
        return {}
    opts = {"pool_pre_ping": True, "pool_recycle": 300, "pool_size": 5, "max_overflow": 2}
    if "postgresql+psycopg" in uri:
        # psycopg3 only: keeps the transaction pooler (port 6543) safe, which cannot hold
        # prepared statements between checkouts. Harmless on the session pooler.
        opts["connect_args"] = {"prepare_threshold": None}
    return opts


load_env_file()


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-change-me-in-production")
    # SQLite by default so the project runs anywhere. Use SUPABASE_DB_* in .env for Supabase Postgres.
    SQLALCHEMY_DATABASE_URI = database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    REGISTRATION_ENABLED = os.environ.get("REGISTRATION_ENABLED", "1") == "1"  # member self-registration
    TRAINER_REGISTRATION_ENABLED = os.environ.get("TRAINER_REGISTRATION_ENABLED", "1") == "1"  # needs owner approval
    WTF_CSRF_TIME_LIMIT = None
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    EXPIRING_SOON_DAYS = 7

    # Contact form Google Sheet Apps Script Web App URL (set in instance/.env or .env)
    GOOGLE_SHEET_WEBHOOK_URL = os.environ.get("GOOGLE_SHEET_WEBHOOK_URL", "")
