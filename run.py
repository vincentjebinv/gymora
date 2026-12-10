"""Development entry point.

Run the app locally with:

    python run.py
"""
from app import create_app

app = create_app()


if __name__ == "__main__":
    app.run(debug=True, use_reloader=False)
