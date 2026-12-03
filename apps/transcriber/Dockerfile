# syntax=docker/dockerfile:1.7
FROM ghcr.io/astral-sh/uv:0.13.7 AS uv

FROM python:3.12-slim-trixie AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --extra whisper --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --extra whisper

FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends tini && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10002 transcriber \
 && useradd --uid 10002 --gid transcriber --home-dir /app --shell /usr/sbin/nologin transcriber \
 && mkdir -p /models && chown transcriber:transcriber /models
WORKDIR /app
COPY --from=build --chown=transcriber:transcriber /app /app
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 WHISPER_DOWNLOAD_ROOT=/models HOME=/tmp
USER transcriber
EXPOSE 8010
ENTRYPOINT ["tini", "--"]
CMD ["uvicorn", "junin_transcriber.app:app", "--host", "0.0.0.0", "--port", "8010", "--workers", "1", "--no-server-header"]
