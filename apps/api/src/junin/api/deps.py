from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from junin.config import get_settings
from junin.db import get_db
from junin.errors import AppError
from junin.models import AuthSession, User
from junin.security import ratelimit
from junin.services.auth import Ctx, csrf_for, resolve_session

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def session_cookie_name() -> str:
    return "__Host-junin_session" if get_settings().secure_cookies else "junin_session"


def csrf_cookie_name() -> str:
    return "__Host-junin_csrf" if get_settings().secure_cookies else "junin_csrf"


@dataclass
class Authed:
    ctx: Ctx
    user: User
    session: AuthSession


def _check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is None:
        referer = request.headers.get("referer")
        if referer:
            parts = referer.split("/")
            origin = "/".join(parts[:3]) if len(parts) >= 3 else None
    if origin is not None and origin.rstrip("/") not in get_settings().origins:
        raise AppError(403, "origin_denied", "Origem da requisição não permitida.")


def db_dep() -> Iterator[Session]:
    yield from get_db()


def current(request: Request, db: Session = Depends(db_dep)) -> Authed:
    token = request.cookies.get(session_cookie_name())
    if not token:
        raise AppError(401, "unauthenticated", "Faça login para continuar.")
    resolved = resolve_session(db, token)
    if resolved is None:
        raise AppError(401, "session_expired", "Sua sessão expirou. Faça login novamente.")
    user, sess = resolved
    if request.method not in SAFE_METHODS:
        _check_origin(request)
        sent = request.headers.get("x-csrf-token", "")
        if not sent or not hmac.compare_digest(sent, csrf_for(sess.id)):
            raise AppError(403, "csrf_failed", "Token de segurança inválido. Recarregue a página.")
    from junin.services.preferences import get_prefs

    prefs = get_prefs(db, sess.workspace_id)
    ctx = Ctx(
        user_id=user.id,
        workspace_id=sess.workspace_id,
        timezone=prefs.timezone,
        actor=f"user:{user.id}",
        session_id=sess.id,
    )
    request.state.workspace_id = sess.workspace_id
    return Authed(ctx=ctx, user=user, session=sess)


def ctx_dep(authed: Authed = Depends(current)) -> Ctx:
    return authed.ctx


def client_ip(request: Request) -> str:
    raw = request.client.host if request.client else "unknown"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def limit(bucket: str, limit_count: int, window_s: int = 60):  # type: ignore[no-untyped-def]
    def _dep(request: Request) -> None:
        ident = str(getattr(request.state, "workspace_id", None) or client_ip(request))
        if not ratelimit.hit(bucket, ident, limit_count, window_s):
            raise AppError(429, "rate_limited", "Muitas requisições. Aguarde um pouco.")

    return _dep


# ---------------------------------------------------------------- cursor pagination


def encode_cursor(sort_value: Any, ident: uuid.UUID) -> str:
    if isinstance(sort_value, datetime):
        sort_value = sort_value.isoformat()
    raw = json.dumps([sort_value, str(ident)]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> tuple[Any, uuid.UUID] | None:
    if not cursor:
        return None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        value, ident = json.loads(raw)
        return value, uuid.UUID(ident)
    except (ValueError, binascii.Error, TypeError) as exc:
        raise AppError(422, "invalid_cursor", "Cursor inválido.") from exc


def clamp_limit(value: int | None) -> int:
    if value is None:
        return 30
    return max(1, min(100, value))
