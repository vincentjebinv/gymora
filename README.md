# GYMORA: Gym Membership and Workout Management

Flask + SQLAlchemy backend, Jinja2 templates, vanilla JS, Chart.js, html5-qrcode.
Roles: **admin**, **trainer**, **member**. Every permission is enforced on the server.

### 🚀 Live Website Demo

**[🌐 Visit GYMORA – Live Demo](https://gymora-5dmb.onrender.com)**

Explore GYMORA, a Gym Management System featuring dedicated dashboards and functionality for Admins, Trainers, and Members.

## Run it (VS Code terminal)

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python scripts\seed.py     # optional: demo data (only runs on an empty database)
python run.py              # http://127.0.0.1:5000
```

Seeding is skipped when the database already has data. To wipe everything and load the demo set again:

```powershell
python scripts\seed.py --reset     # WARNING: deletes all members, trainers, payments, etc.
```

Demo logins (from `seed.py`, local testing only):

| Role | Email | Password |
|---|---|---|
| Admin | admin@gymora.com | admin123 |
| Trainer | ravi@gymora.com | trainer123 |
| Member | member@gymora.com | member123 |

Uses a local SQLite file (`gymora.db`) by default. To use **Supabase** (hosted Postgres):

1. Create a project at [supabase.com](https://supabase.com) (region Mumbai / `ap-south-1` is a good default).
2. Open **Connect** and copy the **Session pooler** details (host `aws-0-<region>.pooler.supabase.com`,
   port `5432`, user `postgres.<project-ref>`) plus the database password. The session pooler works over IPv4;
   the direct `db.<ref>.supabase.co` host is IPv6-only on the free tier and often fails from home networks.
   The transaction pooler (port `6543`) also works: the app disables prepared-statement caching.
3. Put them in `.env` inside the `instance/` folder (it is git-ignored):

```ini
SECRET_KEY=<a long random string>
SUPABASE_DB_HOST=aws-0-ap-south-1.pooler.supabase.com
SUPABASE_DB_PORT=5432
SUPABASE_DB_USER=postgres.<project-ref>
SUPABASE_DB_PASSWORD=<your database password>
SUPABASE_DB_NAME=postgres
```

4. Install the driver and copy your existing data (or seed a clean demo database instead):

```powershell
pip install -r requirements.txt
python scripts\migrate_to_supabase.py     # copies instance/gymora.db -> Supabase, keeps ids and logins
# or, for a fresh demo database instead of a copy:
python scripts\seed.py --reset
python run.py
```

5. In the Supabase **SQL Editor**, run `scripts/supabase_lockdown.sql` so the tables are not
   readable through the public API (anon key). Re-run it after adding tables.

The password needs no URL encoding, and `gymora.db` is never modified by the migration, so deleting
`.env` returns the app to SQLite. `DATABASE_URL` overrides everything. Set `SECRET_KEY` for any real
deployment.

Using MySQL instead is still possible: run `python scripts\setup_mysql.py`, which writes `MYSQL_*` to `.env`.

## Login and registration pages

| Who | Login | Register |
|---|---|---|
| Member | `/login` | `/register` (open) |
| Trainer | `/trainer/login` | `/trainer/register` (owner must approve) |
| Owner / Admin | `/admin/login` | `/admin/register` (first-time setup only) |

- Each login page only accepts accounts of its own role (a trainer cannot sign in on the owner page).
- Owner registration works only while **no owner account exists**, then closes permanently. Use it on a fresh database instead of `seed.py`.
- A trainer application starts as PENDING. The owner is notified, then approves or rejects it under Trainers (filter: Pending). Pending, rejected and inactive trainers cannot sign in, and deactivating a trainer or member cuts off their open session.
- 5 wrong passwords for the same email in 10 minutes locks that login for 10 minutes.
- `TRAINER_REGISTRATION_ENABLED=0` / `REGISTRATION_ENABLED=0` switch off public trainer / member sign-up.

## Assigning members to trainers (owner only)

- Member page → **Assign trainer** (choose one trainer, or none), or
- Trainer page → **Assign members** (tick several members at once).

Only **Active** trainers can be chosen. A trainer who registered themselves stays Pending until approved under Trainers, so they will not appear in the list until then. Trainers cannot assign members to themselves.

## Layout

```
gymora/                          # repository root
├── app/                         # Flask application package
│   ├── __init__.py              create_app() factory, blueprint and error-handler setup
│   ├── config.py                settings (.env / SQLite / MySQL)
│   ├── models.py                SQLAlchemy models
│   ├── utils.py                 shared helpers and business rules
│   ├── frontend_helpers.py      role navigation for the sidebar
│   ├── admin/                   blueprint: owner/admin routes
│   ├── auth/                    blueprint: login, logout, registration
│   ├── core/                    blueprint: notifications, profile, shared pages
│   ├── member/                  blueprint: member routes
│   ├── trainer/                 blueprint: trainer routes
│   ├── templates/               base layouts, components/, admin/, trainer/, member/, auth/, errors/
│   └── static/                  css/ (tokens, components, pages), js/ (charts, QR scanner)
├── instance/                    runtime state (gitignored): *.db, .env
├── scripts/                     seed.py (demo data), migrate_to_supabase.py (copy data), setup_mysql.py (MySQL wizard)
├── tests/                       test suite
├── docs/                        project documentation
├── venv/                        virtual environment (gitignored)
├── .env.example                 example environment variables
├── .gitignore                   git ignore rules
├── LICENSE                      MIT license
├── Dockerfile                   container build
├── docker-compose.yml           local services
├── Makefile                     dev shortcuts (run, test, seed, lint, …)
├── pyproject.toml               project metadata & dependencies
├── requirements.txt             runtime dependencies
├── requirements-dev.txt         dev / test dependencies
├── run.py                       development entry point  ->  python run.py
├── wsgi.py                      production WSGI entry point
└── README.md
```

## Key rules implemented on the backend

- QR: random rotatable token (never the member ID). Server decides entry, exit, duplicate and rejection.
- A membership is created only when a payment is recorded or verified as received by an admin. A member's renewal request stays PENDING until verified. Verification is idempotent.
- Membership status (active / expiring soon / expired / suspended) is computed from dates, never stored.
- Trainers can only see and manage their assigned members and their own workout plans. Members can only see their own data.
- CSRF protection on all forms and API posts, hashed passwords, open-redirect protection on login.

## Decisions I made where the brief was silent (easy to change)

- Members can edit name, phone and password, not email. Trainers can edit their own profile details.
- Trainers have no access to attendance, payments, equipment or maintenance. Admins can view workouts but not edit them.
- No online card payments: payments are recorded by the gym desk or requested by the member and verified by an admin. No card details are ever collected.
- Admins and members get notifications; trainers get none yet.
