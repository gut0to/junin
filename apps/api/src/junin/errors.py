"""RFC 9457 problem+json errors."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("junin.errors")

TITLES = {
    400: "Requisição inválida",
    401: "Não autenticado",
    403: "Acesso negado",
    404: "Não encontrado",
    409: "Conflito",
    413: "Conteúdo grande demais",
    422: "Dados inválidos",
    429: "Muitas requisições",
    503: "Serviço indisponível",
}


class AppError(Exception):
    def __init__(self, status: int, code: str, detail: str, extra: dict[str, Any] | None = None) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.extra = extra or {}


def not_found(what: str = "Recurso") -> AppError:
    return AppError(404, "not_found", f"{what} não encontrado.")


def conflict(detail: str = "O item foi alterado em outro lugar. Recarregue e tente novamente.") -> AppError:
    return AppError(409, "version_conflict", detail)


def invalid(detail: str, code: str = "invalid") -> AppError:
    return AppError(422, code, detail)


def _request_id(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    return rid or str(uuid.uuid4())


def problem(request: Request, status: int, code: str, detail: str, extra: dict[str, Any] | None = None) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"https://junin.local/problems/{code}",
        "title": TITLES.get(status, "Erro"),
        "status": status,
        "code": code,
        "detail": detail,
        "request_id": _request_id(request),
    }
    if extra:
        body.update(extra)
    headers = {"Cache-Control": "no-store"}
    if status == 429:
        headers["Retry-After"] = "60"
    return JSONResponse(body, status_code=status, media_type="application/problem+json", headers=headers)


def install(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return problem(request, exc.status, exc.code, exc.detail, exc.extra)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"loc": [str(p) for p in e.get("loc", [])], "msg": str(e.get("msg", "")), "type": e.get("type")} for e in exc.errors()]
        return problem(request, 422, "validation_error", "Verifique os campos informados.", {"errors": errors})

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return problem(request, exc.status_code, code, str(exc.detail) if exc.status_code != 404 else "Rota não encontrada.")

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled_error", extra={"error_type": type(exc).__name__, "request_id": _request_id(request)})
        return problem(request, 500, "internal_error", "Erro interno. Tente novamente.")
