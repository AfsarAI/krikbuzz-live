.PHONY: help db-up db-down db-logs migrate seed-demo bootstrap-admin backend-dev backend-test backend-lint backend-format frontend-dev frontend-check frontend-build api-up check

help:
	@echo "Krikbuzz Live — Developer Commands"
	@echo "  make db-up           Start local PostgreSQL 16 container"
	@echo "  make db-down         Stop Compose services"
	@echo "  make db-logs         Tail PostgreSQL logs"
	@echo "  make api-up          Build and start db + api via Docker Compose"
	@echo "  make migrate         Run Alembic migrations to head"
	@echo "  make seed-demo       Idempotently seed canonical demo T10 match"
	@echo "  make bootstrap-admin Provision an admin account (reads ADMIN_EMAIL/ADMIN_PASSWORD or prompts)"
	@echo "  make backend-dev     Run FastAPI locally with auto-reload"
	@echo "  make backend-test    Run backend pytest suite"
	@echo "  make backend-lint    Run Ruff linter and format check"
	@echo "  make backend-format  Auto-format backend code with Ruff"
	@echo "  make frontend-dev    Run Vite dev server on :5173"
	@echo "  make frontend-check  Run TypeScript check, ESLint, and production build"
	@echo "  make check           Run all backend and frontend verification checks"

db-up:
	docker compose up -d db

db-down:
	docker compose down

db-logs:
	docker compose logs -f db

api-up:
	docker compose up -d --build db api

migrate:
	cd backend && uv run alembic upgrade head

seed-demo:
	cd backend && uv run python scripts/seed_demo.py

bootstrap-admin:
	cd backend && uv run python scripts/bootstrap_admin.py

backend-dev:
	cd backend && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

backend-test:
	cd backend && uv run pytest

backend-lint:
	cd backend && uv run ruff check app tests alembic scripts && uv run ruff format --check app tests alembic scripts

backend-format:
	cd backend && uv run ruff format app tests alembic scripts

frontend-dev:
	cd frontend && npm run dev

frontend-check:
	cd frontend && npm run typecheck && npm run lint && npm run build

frontend-build:
	cd frontend && npm run build

check: backend-lint backend-test frontend-check
