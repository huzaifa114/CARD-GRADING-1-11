#!/usr/bin/env bash
# ============================================================
# Phase 1 + 2 Full Validation
# Run from monorepo root: bash scripts/validate.sh
# ============================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

pass() { echo -e "${GREEN}✓ $1${NC}"; }
fail() { echo -e "${RED}✗ $1${NC}"; exit 1; }
section() { echo -e "\n${YELLOW}══ $1 ══${NC}"; }

# ── 1. Ruff lint ────────────────────────────────────────────
section "Ruff lint"
ruff check packages/ services/ && pass "ruff check" || fail "ruff check"

# ── 2. Mypy ─────────────────────────────────────────────────
section "Mypy — db-core"
mypy packages/db-core/db_core --ignore-missing-imports && pass "mypy db-core" || fail "mypy db-core"

section "Mypy — auth-service"
mypy services/auth-service/app --ignore-missing-imports && pass "mypy auth-service" || fail "mypy auth-service"

# ── 3. Pytest ────────────────────────────────────────────────
section "Pytest — db-core"
pytest packages/db-core/tests -v && pass "pytest db-core" || fail "pytest db-core"

section "Pytest — auth-service"
pytest services/auth-service/tests -v && pass "pytest auth-service" || fail "pytest auth-service"

# ── 4. Docker build auth-service ─────────────────────────────
section "Docker build — auth-service"
docker compose -f infrastructure/docker-compose.yml build auth-service \
  && pass "docker build auth-service" \
  || fail "docker build auth-service"

# ── 5. Start auth-service + deps ─────────────────────────────
section "Docker Compose up"
docker compose -f infrastructure/docker-compose.yml \
  up -d postgres redis auth-service \
  && pass "docker compose up" \
  || fail "docker compose up"

echo "Waiting 20s for services to be healthy..."
sleep 20

# ── 6. Health check ──────────────────────────────────────────
section "GET /health"
HTTP_STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8001/health)
if [ "$HTTP_STATUS" = "200" ]; then
  pass "/health returned 200"
else
  fail "/health returned $HTTP_STATUS (expected 200)"
fi

# ── 7. Alembic migration ─────────────────────────────────────
section "Alembic upgrade head"
DATABASE_URL="postgresql+asyncpg://ags:ags_dev_pass@localhost:5432/ags_db" \
  alembic -c packages/db-core/alembic.ini upgrade head \
  && pass "alembic upgrade head" \
  || fail "alembic upgrade head"

section "Alembic downgrade -1"
DATABASE_URL="postgresql+asyncpg://ags:ags_dev_pass@localhost:5432/ags_db" \
  alembic -c packages/db-core/alembic.ini downgrade -1 \
  && pass "alembic downgrade -1" \
  || fail "alembic downgrade -1"

# ── Cleanup ───────────────────────────────────────────────────
docker compose -f infrastructure/docker-compose.yml down

echo ""
echo -e "${GREEN}══════════════════════════════════════════${NC}"
echo -e "${GREEN}✅  ALL PHASE 1 + 2 CHECKS PASSED${NC}"
echo -e "${GREEN}   Ready to proceed to Phase 3: Core API${NC}"
echo -e "${GREEN}══════════════════════════════════════════${NC}"
