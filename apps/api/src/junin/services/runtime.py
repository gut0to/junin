"""Settings the owner edits from the UI, layered over `.env` (ADR-010).

`.env` keeps infrastructure and secrets that must exist before the database does (keys, URLs,
service tokens). Everything an owner reasonably toggles — WhatsApp on/off, AI provider and key,
MCP, semantic search, automatic actions — lives in the single `app_settings` row and is applied
with :func:`effective`, which returns a copy of the boot settings with the overrides.

Reads are cached for a few seconds per process; writes invalidate the local cache, and other
processes (worker, scheduler) pick the change up when their cache expires.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from junin.config import Settings, get_settings
from junin.errors import conflict, invalid
from junin.models import AppSetting
from junin.security.crypto import DecryptionError, decrypt, encrypt

log = logging.getLogger("junin.runtime")

CACHE_TTL_S = 5.0
ROW_ID = 1
_KEY_AAD = "app_settings:llm_api_key"  # AEAD context label, not a secret

AiProvider = Literal["rules", "gemini", "xai", "openai", "custom"]

# OpenAI-compatible endpoints the UI offers out of the box. The model is only a suggestion.
PRESETS: dict[str, dict[str, str]] = {
    "gemini": {"label": "Google Gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-flash-lite-latest", "key_url": "https://aistudio.google.com/apikey"},
    "xai": {"label": "xAI Grok", "base_url": "https://api.x.ai/v1", "model": "grok-3-mini", "key_url": "https://console.x.ai"},
    "openai": {"label": "OpenAI", "base_url": "https://api.openai.com/v1", "model": "gpt-4.1-mini", "key_url": "https://platform.openai.com/api-keys"},
}


class RuntimeData(BaseModel):
    """Plain (non-secret) overrides. ``None`` means "use the `.env` value"."""

    whatsapp_enabled: bool | None = None
    ai_provider: AiProvider | None = None
    llm_base_url: str | None = Field(None, max_length=300)
    llm_model: str | None = Field(None, max_length=120)
    mcp_enabled: bool | None = None
    semantic_enabled: bool | None = None
    auto_actions: bool | None = None
    wa_monitor_all_direct: bool | None = None

    @field_validator("llm_base_url")
    @classmethod
    def _https(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        v = v.strip().rstrip("/")
        parsed = urlparse(v)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("o endereço do provedor deve começar com https://")
        if parsed.username or parsed.password:
            raise ValueError("não inclua usuário ou senha no endereço; use o campo de chave")
        return v

    @field_validator("llm_model")
    @classmethod
    def _model(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None


_lock = threading.Lock()
_cache: tuple[float, int, Settings] | None = None


def invalidate() -> None:
    global _cache
    with _lock:
        _cache = None


def _row(db: Session) -> AppSetting | None:
    return db.get(AppSetting, ROW_ID)


def load(db: Session) -> tuple[RuntimeData, dict[str, Any], int]:
    row = _row(db)
    if row is None:
        return RuntimeData(), {}, 0
    return RuntimeData.model_validate(row.data or {}), dict(row.secrets or {}), row.version


def stored_api_key(secrets: dict[str, Any]) -> str | None:
    token = secrets.get("llm_api_key")
    if not token:
        return None
    try:
        return decrypt(str(token), _KEY_AAD)
    except DecryptionError:
        log.warning("runtime_secret_undecryptable", extra={"field": "llm_api_key"})
        return None


def wa_tokens_ok(s: Settings) -> bool:
    return len(s.wa_service_token) >= 32 and len(s.wa_hmac_key) >= 32


def apply(base: Settings, data: RuntimeData, secrets: dict[str, Any]) -> Settings:
    """Pure: the boot settings with the owner's overrides. Unsafe combinations fall back to `.env`."""
    upd: dict[str, Any] = {}
    if data.whatsapp_enabled is True and wa_tokens_ok(base):
        upd["wa_mode"] = "web"
    elif data.whatsapp_enabled is False and base.wa_mode == "web":
        upd["wa_mode"] = "import"
    if data.ai_provider == "rules":
        upd["ai_mode"] = "rules"
    elif data.ai_provider is not None:
        preset = PRESETS.get(data.ai_provider, {})
        base_url = data.llm_base_url or preset.get("base_url") or ""
        model = data.llm_model or preset.get("model") or ""
        key = stored_api_key(secrets)
        if base_url and model and key:
            host = (urlparse(base_url).hostname or "").lower()
            upd.update(
                ai_mode="provider",
                llm_base_url=base_url,
                llm_model=model,
                llm_api_key=key,
                llm_allowed_hosts=",".join(sorted(base.llm_hosts | {host})),
            )
    if data.mcp_enabled is not None:
        upd["mcp_enabled"] = data.mcp_enabled
    if data.semantic_enabled is False:
        upd["embeddings_mode"] = "disabled"
    if data.auto_actions is not None:
        upd["auto_actions"] = data.auto_actions
    if data.wa_monitor_all_direct is not None:
        upd["wa_monitor_all_direct"] = data.wa_monitor_all_direct
    return base.model_copy(update=upd) if upd else base


def effective() -> Settings:
    """Settings in force now: `.env` plus the owner's UI choices (cached a few seconds)."""
    global _cache
    base = get_settings()
    now = time.monotonic()
    with _lock:
        if _cache is not None and _cache[1] == id(base) and now - _cache[0] < CACHE_TTL_S:
            return _cache[2]
    from junin.db import new_session

    try:
        db = new_session()
        try:
            data, secrets, _ = load(db)
        finally:
            db.close()
    except SQLAlchemyError:
        # Database down or not migrated yet: run on `.env` alone rather than failing every request.
        log.warning("runtime_settings_unavailable")
        return base
    result = apply(base, data, secrets)
    with _lock:
        _cache = (now, id(base), result)
    return result


class RuntimePatch(RuntimeData):
    version: int = Field(ge=0)
    # Write-only. Omitted: keep. Empty string: remove the stored key.
    llm_api_key: str | None = Field(None, max_length=400)


SENSITIVE = {"whatsapp_enabled", "ai_provider", "llm_base_url", "llm_api_key", "mcp_enabled", "wa_monitor_all_direct"}


def update(db: Session, patch: RuntimePatch) -> tuple[RuntimeData, dict[str, Any], int, set[str]]:
    """Apply a partial update (only fields the client sent). Returns the changed field names."""
    sent = patch.model_fields_set - {"version"}
    row = _row(db)
    if row is None:
        row = AppSetting(id=ROW_ID, data={}, secrets={}, version=0)
        db.add(row)
        db.flush()
    if row.version != patch.version:
        raise conflict()
    current = RuntimeData.model_validate(row.data or {}).model_dump()
    for name in sent - {"llm_api_key"}:
        current[name] = getattr(patch, name)
    data = RuntimeData.model_validate(current)
    secrets = dict(row.secrets or {})
    if "llm_api_key" in sent:
        key = (patch.llm_api_key or "").strip()
        if key and (len(key) < 8 or any(c.isspace() for c in key)):
            raise invalid("Chave de API inválida.", "invalid_api_key")
        if key:
            secrets["llm_api_key"] = encrypt(key, _KEY_AAD)
        else:
            secrets.pop("llm_api_key", None)
    if data.ai_provider == "custom" and not data.llm_base_url:
        raise invalid("Informe o endereço (https://…) do provedor personalizado.", "base_url_required")
    if data.whatsapp_enabled and not wa_tokens_ok(get_settings()):
        raise invalid("Faltam WA_SERVICE_TOKEN e WA_HMAC_KEY no .env. Rode a instalação (make setup) de novo.", "wa_tokens_missing")
    row.data = data.model_dump(exclude_none=True)
    row.secrets = secrets
    row.version += 1
    db.flush()
    invalidate()
    return data, secrets, row.version, sent


def view(db: Session) -> dict[str, Any]:
    """What the Settings screen shows. Never includes the API key itself."""
    data, secrets, version = load(db)
    base = get_settings()
    eff = apply(base, data, secrets)
    preset = PRESETS.get(data.ai_provider or "", {})
    return {
        "version": version,
        "whatsapp_enabled": eff.wa_mode == "web",
        "whatsapp_available": wa_tokens_ok(base),
        "ai_provider": data.ai_provider or ("custom" if base.llm_configured else "rules"),
        "llm_base_url": data.llm_base_url or (preset.get("base_url") if preset else None) or (base.llm_base_url or None),
        "llm_model": data.llm_model or (preset.get("model") if preset else None) or (base.llm_model or None),
        "llm_key_set": bool(secrets.get("llm_api_key")) or (data.ai_provider is None and bool(base.llm_api_key)),
        "llm_active": eff.llm_configured,
        "mcp_enabled": eff.mcp_enabled,
        "semantic_enabled": eff.embeddings_configured,
        "semantic_available": base.embeddings_configured,
        "semantic_external": base.embeddings_mode == "provider",
        "auto_actions": eff.auto_actions,
        "wa_monitor_all_direct": eff.wa_monitor_all_direct,
        "presets": [{"id": k, **v} for k, v in PRESETS.items()],
    }
