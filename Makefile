.PHONY: run test seed shell lint format install clean

VENV := venv
PY   := $(VENV)/Scripts/python.exe
PIP  := $(VENV)/Scripts/pip.exe

run: ## Run the development server (python run.py)
	$(PY) run.py

seed: ## Seed the database with demo data (python seed.py)
	$(PY) seed.py

test: ## Run the test suite (pytest)
	$(PY) -m pytest

lint: ## Lint the app and scripts (flake8)
	$(PY) -m flake8 app scripts

format: ## Format code with black
	$(PY) -m black app scripts

shell: ## Open an interactive shell with the app context
	$(PY) -c "from app import create_app; import code; code.interact(local=dict(app=create_app()))"

install: ## Install runtime and dev dependencies
	$(PIP) install -r requirements.txt
	$(PIP) install -r requirements-dev.txt

clean: ## Remove Python cache files
	@powershell -Command "Get-ChildItem -Recurse -Filter __pycache__ -Directory | Remove-Item -Recurse -Force; Get-ChildItem -Recurse -Filter *.pyc -File | Remove-Item -Force"
