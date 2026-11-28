.PHONY: dev-backend dev-frontend build run test lint typecheck check refresh-data compare

BACKEND_DIR := backend
FRONTEND_DIR := frontend
PYTHON := $(BACKEND_DIR)/.venv/bin/python
RUFF := $(BACKEND_DIR)/.venv/bin/ruff
MYPY := $(BACKEND_DIR)/.venv/bin/mypy
PYTEST := $(BACKEND_DIR)/.venv/bin/pytest
UVICORN := $(BACKEND_DIR)/.venv/bin/uvicorn

dev-backend:
	cd $(BACKEND_DIR) && .venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

dev-frontend:
	cd $(FRONTEND_DIR) && npm run dev

build:
	cd $(FRONTEND_DIR) && npm run build

run: build
	cd $(BACKEND_DIR) && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000

lint:
	cd $(BACKEND_DIR) && .venv/bin/ruff check app tests

typecheck:
	cd $(BACKEND_DIR) && .venv/bin/mypy app
	cd $(FRONTEND_DIR) && npm run typecheck

test:
	cd $(BACKEND_DIR) && .venv/bin/pytest -v
	cd $(FRONTEND_DIR) && npm run test

check: lint typecheck test build

refresh-data:
	cd $(BACKEND_DIR) && .venv/bin/python -m app.cli refresh-mta

compare:
	./scripts/compare.sh
