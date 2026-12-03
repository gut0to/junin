# syntax=docker/dockerfile:1.7
# Build context: repository root (needs contracts/ and prompts/).
FROM ghcr.io/astral-sh/uv:0.13.7 AS uv

FROM python:3.12-slim-trixie AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY apps/api/src ./src
COPY apps/api/alembic.ini ./alembic.ini
COPY apps/api/migrations ./migrations
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

FROM python:3.12-slim-trixie AS runtime
# postgresql-client 17 (pg_dump/pg_restore for backup/restore, same major as the database).
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-client tini \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 junin \
 && useradd --uid 10001 --gid junin --home-dir /app --shell /usr/sbin/nologin junin \
 && mkdir -p /data/media /data/tombstones /backups/.tmp \
 && chown -R junin:junin /data /backups
WORKDIR /app
COPY --from=build --chown=junin:junin /app /app
COPY --chown=junin:junin contracts /app/contracts
COPY --chown=junin:junin prompts /app/prompts
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER junin
EXPOSE 8000
ENTRYPOINT ["tini", "--"]
# One worker: the WhatsApp QR handoff lives in API memory (ADR-002, ADR-007).
CMD ["junin", "serve", "--host", "0.0.0.0", "--port", "8000"]

# Test image (not deployed): the runtime image plus dev dependencies and tests, so the backup/restore
# roundtrip runs with the same pg_dump/pg_restore as production. Built only with --target test.
FROM runtime AS test
USER root
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/app/.venv UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --project /app
COPY --chown=junin:junin apps/api/tests /app/tests
COPY --chown=junin:junin fixtures /app/fixtures
COPY --chown=junin:junin .env.example /app/.env.example
USER junin
ENV JUNIN_TEST_TMP=/tmp/junin-tests
CMD ["pytest", "-q", "-p", "no:cacheprovider"]
