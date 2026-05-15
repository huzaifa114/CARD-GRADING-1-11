.PHONY: up down build test lint typecheck migrate worker-preprocess worker-infer worker-grade logs

# ── Local dev stack ──────────────────────────────────────────
up:
	docker compose -f infrastructure/docker-compose.yml up -d

down:
	docker compose -f infrastructure/docker-compose.yml down

build:
	docker compose -f infrastructure/docker-compose.yml build

gpu-up:
	docker compose -f infrastructure/docker-compose.yml \
	              -f infrastructure/docker-compose.gpu.yml up -d

logs:
	docker compose -f infrastructure/docker-compose.yml logs -f

# ── Quality ──────────────────────────────────────────────────
lint:
	ruff check packages/ services/

typecheck:
	mypy packages/ services/ --ignore-missing-imports

test:
	pytest packages/ services/ -x -v --cov=. --cov-report=term-missing

# ── Database ─────────────────────────────────────────────────
migrate:
	alembic -c packages/db-core/alembic.ini upgrade head

migrate-down:
	alembic -c packages/db-core/alembic.ini downgrade -1

revision:
	@read -p "Migration name: " name; \
	alembic -c packages/db-core/alembic.ini revision --autogenerate -m "$$name"

# ── Workers (local) ──────────────────────────────────────────
worker-preprocess:
	celery -A services.preprocessing-worker.app.celery_app worker \
	       -Q ags.preprocess -c 4 --loglevel=info

worker-infer:
	celery -A services.inference-worker.app.celery_app worker \
	       -Q ags.infer -c 2 --loglevel=info

worker-grade:
	celery -A services.grading-worker.app.celery_app worker \
	       -Q ags.grade -c 8 --loglevel=info

flower:
	celery -A services.grading-worker.app.celery_app flower --port=5555
