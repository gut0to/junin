# syntax=docker/dockerfile:1.7
FROM ghcr.io/astral-sh/uv:0.13.7 AS uv

FROM python:3.12-slim-trixie AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --extra model --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --extra model

FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends tini && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10003 embedder \
 && useradd --uid 10003 --gid embedder --home-dir /app --shell /usr/sbin/nologin embedder \
 && mkdir -p /models && chown embedder:embedder /models
WORKDIR /app
COPY --from=build --chown=embedder:embedder /app /app
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 EMBEDDER_CACHE_DIR=/models HOME=/tmp
USER embedder
EXPOSE 8020
ENTRYPOINT ["tini", "--"]
CMD ["uvicorn", "junin_embedder.app:app", "--host", "0.0.0.0", "--port", "8020", "--workers", "1", "--no-server-header"]
