#!/bin/sh
# Lint, typecheck, unit/integration tests and builds for every app. Fails on the first error.
# Needs: uv, Node 22 (npm), Docker (test database/redis from compose.test.yml).
set -eu
cd "$(dirname "$0")/.."
ROOT="$(pwd)"

step() { printf '\n==> %s\n' "$*"; }

step "Dependências de teste (Postgres/Redis isolados em 127.0.0.1)"
docker compose -f compose.test.yml up -d --wait

step "API: ruff, mypy, pytest (com cobertura)"
cd "$ROOT/apps/api"
uv sync --frozen
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pytest -q

step "Transcritor: ruff, mypy, pytest"
cd "$ROOT/apps/transcriber"
uv sync --frozen
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pytest -q

step "Embedder: ruff, mypy, pytest"
cd "$ROOT/apps/embedder"
uv sync --frozen
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pytest -q

step "Web: lint, typecheck, unit, build"
cd "$ROOT/apps/web"
npm ci --no-audit --no-fund
npm run lint -- --max-warnings 0
npm run typecheck
npm test
npm run build

step "Coletor WhatsApp: lint, typecheck, unit, build"
cd "$ROOT/apps/wa-collector"
PUPPETEER_SKIP_DOWNLOAD=1 npm ci --no-audit --no-fund
npm run lint
npm run typecheck
npm test
npm run build

step "Compose: validação da configuração"
cd "$ROOT"
if [ -f .env ]; then docker compose config --quiet; else POSTGRES_PASSWORD=check docker compose --env-file .env.example config --quiet; fi

printf '\nTudo verde.\n'
