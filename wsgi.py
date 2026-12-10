"""Production WSGI entry point (e.g. gunicorn or uWSGI).

    gunicorn wsgi:application
"""
from app import create_app

application = create_app()
