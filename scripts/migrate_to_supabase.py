"""Copy the GYMORA database into Supabase Postgres (or any other target database).

    python scripts/migrate_to_supabase.py

Reads the local SQLite file (gymora.db) by default and writes everything to the database
configured through .env (SUPABASE_DB_* / DATABASE_URL). Row ids are preserved so every
relationship survives, and Postgres id sequences are reset afterwards - without that,
the first new member / payment / check-in would fail with a duplicate-key error.

    python scripts/migrate_to_supabase.py --force      # wipe the target and copy again
    python scripts/migrate_to_supabase.py --source gymora.db --target sqlite:///copy.db

The existing gymora.db is never modified, so it stays available as a rollback.
"""
import argparse
import os
import sys

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import BASE_DIR, database_uri  # noqa: E402  (loads .env)
from app.models import db  # noqa: E402
import app.models  # noqa: E402,F401  (registers every table on db.metadata)

# Parents before children so foreign keys are always satisfied.
COPY_ORDER = [
    "users",
    "trainers",
    "members",
    "plans",
    "payments",
    "memberships",
    "attendance",
    "equipment",
    "maintenance_reports",
    "workout_plans",
    "exercises",
    "notifications",
]


def as_url(value):
    """Accept a plain file path (gymora.db) as well as a full SQLAlchemy URL."""
    return value if "://" in value else "sqlite:///" + os.path.abspath(value)


def same_database(a, b):
    """True when two URLs clearly point at the same database."""
    ua, ub = make_url(a), make_url(b)
    if ua.get_backend_name() != ub.get_backend_name():
        return False
    if ua.get_backend_name() == "sqlite":
        return os.path.abspath(ua.database or "") == os.path.abspath(ub.database or "")
    return (ua.host, ua.port, ua.database) == (ub.host, ub.port, ub.database)


def table_count(conn, table):
    return conn.execute(select(func.count()).select_from(table)).scalar() or 0


def wipe_target(conn, is_postgres):
    if is_postgres:
        names = ", ".join(f'"{name}"' for name in reversed(COPY_ORDER))
        conn.execute(text(f"TRUNCATE TABLE {names} RESTART IDENTITY CASCADE"))
    else:
        for name in reversed(COPY_ORDER):
            conn.execute(db.metadata.tables[name].delete())


def reset_sequences(conn):
    """Point every Postgres id sequence at max(id) so future inserts do not collide."""
    for name in COPY_ORDER:
        table = db.metadata.tables[name]
        conn.execute(text(
            f"SELECT setval(pg_get_serial_sequence('{name}', 'id'), "
            f"COALESCE((SELECT MAX(id) FROM \"{name}\"), 0) + 1, false)"
        ))
    print("  sequences reset for all tables")


def main():
    parser = argparse.ArgumentParser(description="Copy GYMORA data into Supabase Postgres.")
    parser.add_argument("--source", help="source database URL (default: local sqlite:///gymora.db)")
    parser.add_argument("--target", help="target database URL (default: DATABASE_URL / SUPABASE_DB_* from .env)")
    parser.add_argument("--force", action="store_true", help="wipe the target tables before copying")
    args = parser.parse_args()

    source_uri = as_url(args.source) if args.source else "sqlite:///" + os.path.join(BASE_DIR, "instance", "gymora.db")
    target_uri = as_url(args.target) if args.target else database_uri()
    local_sqlite = "sqlite:///" + os.path.join(BASE_DIR, "instance", "gymora.db")

    if not args.target and target_uri == local_sqlite:
        sys.exit("No Supabase settings found. Fill SUPABASE_DB_* in .env (or pass --target).")
    if same_database(source_uri, target_uri):
        sys.exit("Source and target are the same database. Nothing to do.")

    source_url = make_url(source_uri)
    if source_url.get_backend_name() == "sqlite" and source_url.database not in (None, ":memory:"):
        if not os.path.exists(source_url.database):
            sys.exit(f"Source database not found: {source_url.database}")

    target_is_postgres = make_url(target_uri).get_backend_name() == "postgresql"
    print(f"Source: {source_uri}")
    print(f"Target: {make_url(target_uri).render_as_string(hide_password=True)}"
          f"{' (Postgres)' if target_is_postgres else ''}")

    source = create_engine(source_uri)
    target = create_engine(target_uri, pool_pre_ping=True)

    with source.connect() as src:
        existing = set(src.dialect.get_table_names(src))
        missing = [name for name in COPY_ORDER if name not in existing]
        if missing:
            sys.exit("Source is missing tables: " + ", ".join(missing))

    db.metadata.create_all(target)  # creates the schema if the target is empty
    print("Schema ready.")

    with source.connect() as src, target.begin() as tgt:
        users = db.metadata.tables["users"]
        if table_count(tgt, users) and not args.force:
            sys.exit("Target already has data. Re-run with --force to wipe it and copy again.")
        if args.force:
            wipe_target(tgt, target_is_postgres)
            print("Target wiped.")

        expected = {}
        for name in COPY_ORDER:
            table = db.metadata.tables[name]
            rows = [dict(row._mapping) for row in src.execute(select(table))]
            expected[name] = len(rows)
            if rows:
                tgt.execute(table.insert(), rows)
            print(f"  {name:<20} {len(rows):>5} rows")

        if target_is_postgres:
            reset_sequences(tgt)

        problems = []
        for name in COPY_ORDER:
            actual = table_count(tgt, db.metadata.tables[name])
            if actual != expected[name]:
                problems.append(f"{name}: expected {expected[name]}, found {actual}")
        if problems:
            raise SystemExit("Row count mismatch, rolling back:\n  " + "\n  ".join(problems))

    print("\nDone. Row counts match on the target.")
    print("Next:  python run.py   then sign in as admin@gymora.com / admin123")


if __name__ == "__main__":
    main()
