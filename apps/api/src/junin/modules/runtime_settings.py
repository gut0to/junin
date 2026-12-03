"""Settings screen: what the owner turns on and off without editing `.env` (ADR-010)."""

from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from junin.api.deps import Authed, current, db_dep, limit
from junin.errors import AppError, invalid
from junin.intelligence import llm
from junin.services import runtime
from junin.services.audit import audit
from junin.services.auth import require_recent_auth

router = APIRouter(tags=["settings"])


@router.get("/settings/runtime")
def get_runtime(db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> dict[str, Any]:
    return runtime.view(db)


@router.patch("/settings/runtime")
def patch_runtime(body: runtime.RuntimePatch, db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> dict[str, Any]:
    sent = body.model_fields_set - {"version"}
    if sent & runtime.SENSITIVE:
        # Turning on collection, external AI or MCP, or changing where the AI key is sent.
        require_recent_auth(authed.session)
    if body.llm_base_url and "llm_base_url" in sent:
        _check_public_https(body.llm_base_url)
    _, _, _, changed = runtime.update(db, body)
    audit(db, authed.ctx.workspace_id, authed.ctx.actor, "settings.runtime_updated", "app_settings", None, fields=",".join(sorted(changed)))
    db.commit()
    return runtime.view(db)


class AiTestIn(BaseModel):
    provider: runtime.AiProvider
    base_url: str | None = Field(None, max_length=300)
    model: str | None = Field(None, max_length=120)
    # Omitted: test with the stored key.
    api_key: str | None = Field(None, max_length=400)


@router.post("/settings/runtime/test-ai", dependencies=[Depends(limit("ai_test", 10))])
def test_ai(body: AiTestIn, db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> dict[str, Any]:
    """Sends one fixed, data-free prompt to check address, model and key. Nothing is saved."""
    if body.provider == "rules":
        return {"ok": True, "code": "ok", "message": "Modo regras: funciona sem provedor.", "latency_ms": 0}
    require_recent_auth(authed.session)
    preset = runtime.PRESETS.get(body.provider, {})
    _, secrets, _ = runtime.load(db)
    base_url = (body.base_url or "").strip().rstrip("/") or preset.get("base_url") or ""
    model = (body.model or "").strip() or preset.get("model") or ""
    if not base_url or not model:
        raise invalid("Informe o endereço e o modelo do provedor.", "provider_incomplete")
    _check_public_https(base_url)
    key = (body.api_key or "").strip() or runtime.stored_api_key(secrets) or ""
    if not key:
        raise invalid("Cole a chave de API para testar.", "api_key_required")
    r = llm.probe(base_url, model, key)
    audit(db, authed.ctx.workspace_id, authed.ctx.actor, "settings.ai_tested", "app_settings", None, provider=body.provider, result=r.code)
    db.commit()
    message = "Conexão funcionando." if r.ok else llm.PROBE_MESSAGES.get(r.code, f"Falhou ({r.code}).")
    return {"ok": r.ok, "code": r.code, "message": message, "latency_ms": r.latency_ms, "detail": r.detail, "suggestions": r.suggestions}


def _check_public_https(url: str) -> None:
    """The owner types this address; still refuse targets inside the server's own network."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host:
        raise invalid("O endereço do provedor deve começar com https://", "https_required")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if not ip.is_global:
            raise invalid("Endereço interno não é permitido para o provedor de IA.", "private_host")
        return
    if "." not in host or host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan", ".home")):
        raise AppError(422, "private_host", "Endereço interno não é permitido para o provedor de IA.")
