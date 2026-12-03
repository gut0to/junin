from __future__ import annotations

import contextlib
import logging
import time
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.routing import Route

from junin import errors
from junin.api.deps import db_dep
from junin.config import get_settings
from junin.logging_setup import configure_logging
from junin.modules import account, chat, contacts, events, imports, inbox, integrations, memory, notes, projects, reminders, search, tasks

log = logging.getLogger("junin.api")


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    settings.validate_for_boot()

    mcp_asgi = None
    if settings.mcp_enabled:
        from junin.mcp_server import build_app

        mcp_asgi = build_app()

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if mcp_asgi is not None:
            from junin.mcp_server import mcp

            async with mcp.session_manager.run():
                yield
        else:
            yield

    app = FastAPI(
        title="Junin API",
        version="0.1.0",
        description="API do Junin, secretário pessoal. Erros seguem application/problem+json.",
        lifespan=lifespan,
        docs_url="/api/docs" if not settings.is_production else None,
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    errors.install(app)

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        rid = request.headers.get("x-request-id") or str(uuid.uuid4())
        if len(rid) > 64:
            rid = str(uuid.uuid4())
        request.state.request_id = rid
        started = time.monotonic()
        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        if request.url.path.startswith(("/api/", "/internal/", "/mcp")):
            response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        log.info(
            "request",
            extra={
                "request_id": rid,
                "method": request.method,
                "path": getattr(request.scope.get("route"), "path", "unmatched"),
                "status": response.status_code,
                "latency_ms": int((time.monotonic() - started) * 1000),
            },
        )
        return response

    api = APIRouter(prefix="/api/v1")
    for module in (account, tasks, notes, projects, events, reminders, contacts, inbox, memory, search, imports, integrations, chat):
        api.include_router(module.router)
    app.include_router(api)
    app.include_router(integrations.internal)

    health = APIRouter(prefix="/health", tags=["health"])

    @health.get("/live")
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @health.get("/ready")
    def ready(db: Session = Depends(db_dep)) -> JSONResponse:
        checks: dict[str, str] = {}
        try:
            db.execute(text("SELECT 1"))
            rev = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
            checks["database"] = "ok"
            checks["migration"] = str(rev)
        except Exception:  # noqa: BLE001
            checks["database"] = "unavailable"
        try:
            import redis

            redis.Redis.from_url(settings.redis_url, socket_timeout=0.5, socket_connect_timeout=0.5).ping()
            checks["broker"] = "ok"
        except Exception:  # noqa: BLE001
            checks["broker"] = "degraded"
        ok = checks["database"] == "ok"
        return JSONResponse({"status": "ok" if ok else "unavailable", "checks": checks}, status_code=200 if ok else 503)

    app.include_router(health)

    if mcp_asgi is not None:
        app.router.routes.append(Route("/mcp", endpoint=mcp_asgi, methods=["GET", "POST", "DELETE"]))

    return app
