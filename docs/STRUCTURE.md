# Project Structure

GYMORA follows a standard Flask application layout. No business logic was changed during
reorganisation — only file locations and import paths were adjusted.

```
gymora/                         # repository root
├── app/                        # Flask application package
│   ├── __init__.py             # application factory: create_app()
│   ├── config.py               # configuration (database, session, etc.)
│   ├── models.py               # SQLAlchemy models + db instance
│   ├── utils.py                # shared helpers (formatters, auth, paging, …)
│   ├── frontend_helpers.py     # template navigation / view helpers
│   ├── admin/                  # admin blueprint
│   │   ├── __init__.py
│   │   └── routes.py
│   ├── auth/                   # authentication blueprint
│   │   ├── __init__.py
│   │   └── routes.py
│   ├── core/                   # cross-role pages + JSON API (profile, notifications, /api/…)
│   │   ├── __init__.py
│   │   └── routes.py
│   ├── member/                 # member blueprint
│   │   ├── __init__.py
│   │   └── routes.py
│   └── trainer/                # trainer blueprint
│       ├── __init__.py
│       └── routes.py
│   ├── static/                 # CSS, JS, images
│   │   ├── css/
│   │   └── js/
│   └── templates/              # Jinja templates
│       ├── base.html
│       ├── components/
│       ├── errors/
│       ├── admin/
│       ├── auth/
│       ├── member/
│       └── trainer/
├── instance/                   # runtime state (gitignored): *.db, .env
├── scripts/                    # one-off scripts (seed, migrations, …)
├── tests/                      # pytest test suite
├── docs/                       # project documentation
├── venv/                       # virtual environment (gitignored)
├── .env.example                # example environment variables
├── .gitignore                  # git ignore rules
├── Dockerfile                  # container build
├── docker-compose.yml          # local services (db, …)
├── Makefile                    # dev shortcuts (run, test, seed, lint, …)
├── pyproject.toml              # project metadata & dependencies
├── requirements.txt            # runtime dependencies
├── requirements-dev.txt        # dev / test dependencies
├── run.py                      # development entry point
├── wsgi.py                     # production entry point (gunicorn / uWSGI)
└── README.md
```

## Key conventions

- **Blueprints live under `app/<name>/`** with `routes.py` and an `__init__.py` that
  re-exports `bp`.
- **Relative imports** inside the package (`from .models import …`, `from ..utils import …`)
  keep modules decoupled from the package name.
- **`instance/`** holds the SQLite databases and `.env`. It is gitignored so secrets and
  local data are never committed.
- **Entry points**: `run.py` (development), `wsgi.py` (production WSGI), `seed.py` (demo
  data), `scripts/` (ad-hoc tooling).
