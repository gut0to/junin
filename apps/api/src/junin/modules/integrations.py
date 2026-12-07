"""Capabilities status, WhatsApp collector control, MCP tokens and internal collector endpoints."""

from __future__ import annotations

import hashlib
import hmac
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from junin.api.deps import Authed, ctx_dep, current, db_dep, limit
from junin.errors import AppError, invalid
from junin.intelligence import llm
from junin.models import ApiToken, Connection, Contact, Delivery, Embedding, IngestNonce, JobRun, Message, Outbox, UsageDaily
from junin.security.crypto import decrypt, encrypt, lookup_hash, new_token, token_hash
from junin.services import runtime
from junin.services.audit import audit
from junin.services.auth import Ctx, require_recent_auth
from junin.services.common import get_owned
from junin.services.ingest import find_contact, ingest_envelope
from junin.services.media import MediaRejected, store_audio
from junin.services.runtime import effective
from junin.timeutil import utcnow

router = APIRouter(tags=["integrations"])
internal = APIRouter(prefix="/internal", tags=["internal"], include_in_schema=False)
HEARTBEAT_STALE = timedelta(minutes=2)

# QR codes live only in process memory with a short TTL (never DB, never logs).
_qr_lock = threading.Lock()
_qr_store: dict[str, tuple[str, float]] = {}
QR_TTL_S = 60


def _qr_put(conn_id: str, qr: str | None) -> None:
    with _qr_lock:
        if qr:
            _qr_store[conn_id] = (qr, time.monotonic() + QR_TTL_S)
        else:
            _qr_store.pop(conn_id, None)


# The chat picker: the owner asks, the collector sends names + recency of recent direct chats,
# kept only in memory for a few minutes (never stored, never logged).
_chats_lock = threading.Lock()
_chats_wanted: dict[str, float] = {}
_chats_store: dict[str, tuple[float, list[dict[str, Any]]]] = {}
CHATS_WANT_S = 120
CHATS_TTL_S = 600


def _chats_request(conn_id: str) -> None:
    with _chats_lock:
        _chats_wanted[conn_id] = time.monotonic() + CHATS_WANT_S


def _chats_requested(conn_id: str) -> bool:
    with _chats_lock:
        return _chats_wanted.get(conn_id, 0.0) > time.monotonic()


def _chats_put(conn_id: str, chats: list[dict[str, Any]] | None) -> None:
    with _chats_lock:
        if chats is None:
            _chats_store.pop(conn_id, None)
            _chats_wanted.pop(conn_id, None)
        else:
            _chats_store[conn_id] = (time.monotonic() + CHATS_TTL_S, chats)


def _chats_get(conn_id: str) -> list[dict[str, Any]] | None:
    with _chats_lock:
        item = _chats_store.get(conn_id)
        if item and item[0] > time.monotonic():
            return item[1]
        _chats_store.pop(conn_id, None)
        return None


def _chat_key(ref: str) -> str:
    return hashlib.sha256(("chat:" + ref).encode()).hexdigest()[:24]


def _qr_get(conn_id: str) -> tuple[str, float] | None:
    with _qr_lock:
        item = _qr_store.get(conn_id)
        if item and item[1] > time.monotonic():
            return item
        _qr_store.pop(conn_id, None)
        return None


# ---------------------------------------------------------------- status


def whatsapp_status(db: Session, ws: uuid.UUID) -> dict[str, Any]:
    s = effective()
    conn = db.scalar(select(Connection).where(Connection.workspace_id == ws, Connection.source == "whatsapp_web"))
    available = runtime.wa_tokens_ok(s)
    if s.wa_mode != "web":
        off_detail = "WhatsApp desligado. Toque em Conectar para vincular pelo QR." if available else "Coletor sem credenciais internas: rode a instalação de novo. Enquanto isso, use a importação."
        return {"mode": s.wa_mode, "status": "disabled", "available": available, "detail": off_detail}
    if conn is None or conn.consent_at is None:
        return {"mode": "web", "status": "disabled", "available": available, "detail": "Ainda não vinculado. Toque em Conectar para ler o QR."}
    status = conn.status
    detail = None
    now = utcnow()
    if conn.desired_state == "running" and (conn.heartbeat_at is None or now - conn.heartbeat_at > HEARTBEAT_STALE):
        status = "degraded" if conn.heartbeat_at else "connecting"
        detail = "Sem sinal recente do coletor. Mensagens desse período podem não ter sido capturadas."
    return {
        "mode": "web",
        "available": available,
        "auto_actions": s.auto_actions,
        "monitor_all_direct": s.wa_monitor_all_direct,
        "connection_id": str(conn.id),
        "status": status,
        "desired_state": conn.desired_state,
        "heartbeat_at": conn.heartbeat_at,
        "last_event_at": conn.last_event_at,
        "last_error_code": conn.last_error_code,
        "gap_started_at": conn.gap_started_at,
        "gap_ended_at": conn.gap_ended_at,
        "consent_at": conn.consent_at,
        "adapter_version": conn.adapter_version,
        "qr_available": _qr_get(str(conn.id)) is not None,
        "detail": detail,
    }


@router.get("/integrations")
def integrations(db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> dict[str, Any]:
    s = effective()
    ws = ctx.workspace_id
    now = utcnow()
    usage = db.get(UsageDaily, {"workspace_id": ws, "day": now.date()})
    ok_budget, budget_reason = llm.budget_status(db, ws) if s.llm_configured else (True, None)
    jobs = {j.name: j for j in db.scalars(select(JobRun))}
    oldest = db.scalar(select(func.min(Outbox.created_at)).where(Outbox.state.in_(["pending", "published", "processing"])))
    failed: dict[str, int] = {
        str(ch): int(n)
        for ch, n in db.execute(
            select(Delivery.channel, func.count()).where(Delivery.workspace_id == ws, Delivery.status.in_(["failed", "dead"]), Delivery.updated_at > now - timedelta(days=7)).group_by(Delivery.channel)
        ).all()
    }
    last_grok = db.scalar(select(Delivery).where(Delivery.workspace_id == ws, Delivery.channel == "grok").order_by(Delivery.updated_at.desc()).limit(1))

    def job(name: str) -> dict[str, Any] | None:
        j = jobs.get(name)
        return {"last_finished_at": j.last_finished_at, "last_status": j.last_status, "last_error_code": j.last_error_code} if j else None

    return {
        "whatsapp": whatsapp_status(db, ws),
        "ai": {
            "mode": s.ai_mode,
            "engine": "provider" if s.llm_configured else "rules",
            "model": s.llm_model if s.llm_configured else None,
            "circuit_open": llm.breaker.open,
            "budget_ok": ok_budget,
            "budget_reason": budget_reason,
            "tokens_today": (usage.tokens_in + usage.tokens_out) if usage else 0,
            "cost_today_usd": round(usage.cost_usd, 4) if usage else 0.0,
            "errors_today": usage.errors if usage else 0,
            "detail": None if s.llm_configured else "Sem provedor de IA: análise por regras conservadoras.",
        },
        "push": {"configured": s.push_configured, "failed_7d": failed.get("web_push", 0)},
        "grok_webhook": {
            "configured": s.webhook_configured,
            "failed_7d": failed.get("grok", 0),
            "last_status": last_grok.status if last_grok else None,
            "last_error_code": last_grok.last_error_code if last_grok else None,
            "note": "Requisição aceita não comprova que a notificação chegou ao titular.",
        },
        "mcp": {
            "enabled": s.mcp_enabled,
            "active_tokens": db.scalar(select(func.count()).where(ApiToken.workspace_id == ws, ApiToken.revoked_at.is_(None))) or 0,
            "endpoint": f"{s.app_base_url}/mcp" if s.mcp_enabled else None,
        },
        "transcriber": {"configured": bool(s.transcriber_url), "audio_enabled": s.wa_audio_enabled},
        "semantic_search": {
            "mode": s.embeddings_mode if s.embeddings_configured else "disabled",
            "model": s.embeddings_model if s.embeddings_configured else None,
            "external": s.embeddings_configured and s.embeddings_mode == "provider",
            "indexed": db.scalar(select(func.count()).where(Embedding.workspace_id == ws)) or 0,
            "detail": None if s.embeddings_configured else "Busca semântica desligada: a busca usa só o texto.",
        },
        "scheduler": job("scheduler"),
        "dispatcher": job("dispatcher"),
        "outbox": {
            "pending": db.scalar(select(func.count()).where(Outbox.state.in_(["pending", "published", "processing"]))) or 0,
            "dead": db.scalar(select(func.count()).where(Outbox.state == "dead")) or 0,
            "oldest_age_s": int((now - oldest).total_seconds()) if oldest else 0,
        },
    }


# ---------------------------------------------------------------- whatsapp control


class StartIn(BaseModel):
    confirm_terms: bool = Field(description="Titular confirma autorização, conta de teste e ciência dos termos/riscos")
    auto_actions: bool | None = Field(None, description="Criar tarefas e lembretes automaticamente a partir das conversas monitoradas")
    monitor_all_direct: bool | None = Field(None, description="Monitorar todas as conversas individuais (grupos nunca)")


@router.post("/integrations/whatsapp/start")
def wa_start(body: StartIn, db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> dict[str, Any]:
    s = effective()
    if not runtime.wa_tokens_ok(s):
        raise AppError(409, "wa_unavailable", "Faltam WA_SERVICE_TOKEN e WA_HMAC_KEY no .env. Rode a instalação de novo.")
    if not body.confirm_terms:
        raise invalid("Confirme a autorização e a ciência dos riscos.", "consent_required")
    require_recent_auth(authed.session)
    ws = authed.ctx.workspace_id
    if s.wa_mode != "web":
        # Clicking "Conectar" is the owner's explicit choice: switch WhatsApp on for this server.
        _, _, version = runtime.load(db)
        runtime.update(db, runtime.RuntimePatch(version=version, whatsapp_enabled=True))
        audit(db, ws, authed.ctx.actor, "settings.runtime_updated", "app_settings", None, fields="whatsapp_enabled")
    if body.auto_actions is not None:
        _, _, version = runtime.load(db)
        runtime.update(db, runtime.RuntimePatch(version=version, auto_actions=body.auto_actions))
    if body.monitor_all_direct is not None:
        _, _, version = runtime.load(db)
        runtime.update(db, runtime.RuntimePatch(version=version, wa_monitor_all_direct=body.monitor_all_direct))
        audit(db, ws, authed.ctx.actor, "settings.runtime_updated", "app_settings", None, fields="wa_monitor_all_direct")
    conn = db.scalar(select(Connection).where(Connection.workspace_id == ws, Connection.source == "whatsapp_web"))
    if conn is None:
        conn = Connection(workspace_id=ws, source="whatsapp_web")
        db.add(conn)
    conn.consent_at = conn.consent_at or utcnow()
    conn.desired_state = "running"
    conn.status = "connecting"
    db.flush()
    audit(db, ws, authed.ctx.actor, "consent.whatsapp_linked", "connection", conn.id)
    db.commit()
    return whatsapp_status(db, ws)


@router.post("/integrations/whatsapp/stop")
def wa_stop(db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> dict[str, Any]:
    conn = db.scalar(select(Connection).where(Connection.workspace_id == ctx.workspace_id, Connection.source == "whatsapp_web"))
    if conn is None:
        raise AppError(404, "not_found", "Conexão não encontrada.")
    conn.desired_state = "stopped"
    audit(db, ctx.workspace_id, ctx.actor, "whatsapp.stopped", "connection", conn.id)
    db.commit()
    return whatsapp_status(db, ctx.workspace_id)


@router.post("/integrations/whatsapp/logout")
def wa_logout(db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> dict[str, Any]:
    require_recent_auth(authed.session)
    conn = db.scalar(select(Connection).where(Connection.workspace_id == authed.ctx.workspace_id, Connection.source == "whatsapp_web"))
    if conn is None:
        raise AppError(404, "not_found", "Conexão não encontrada.")
    conn.desired_state = "logout"
    conn.consent_at = None
    _qr_put(str(conn.id), None)
    _chats_put(str(conn.id), None)
    audit(db, authed.ctx.workspace_id, authed.ctx.actor, "consent.whatsapp_unlinked", "connection", conn.id)
    db.commit()
    return whatsapp_status(db, authed.ctx.workspace_id)


@router.get("/integrations/whatsapp/qr")
def wa_qr(db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> Response:
    require_recent_auth(authed.session)
    conn = db.scalar(select(Connection).where(Connection.workspace_id == authed.ctx.workspace_id, Connection.source == "whatsapp_web"))
    item = _qr_get(str(conn.id)) if conn else None
    if item is None:
        raise AppError(404, "qr_unavailable", "Nenhum QR disponível agora. Aguarde o coletor gerar um novo.")
    qr, expires = item
    audit(db, authed.ctx.workspace_id, authed.ctx.actor, "whatsapp.qr_viewed", "connection", conn.id if conn else None)
    db.commit()
    from fastapi.responses import JSONResponse

    return JSONResponse({"qr": qr, "expires_in_s": int(expires - time.monotonic())}, headers={"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"})


def _linked_connection(db: Session, ws: uuid.UUID) -> Connection:
    conn = db.scalar(select(Connection).where(Connection.workspace_id == ws, Connection.source == "whatsapp_web"))
    if conn is None or conn.consent_at is None or effective().wa_mode != "web":
        raise AppError(409, "wa_not_linked", "Conecte o WhatsApp primeiro.")
    return conn


@router.get("/integrations/whatsapp/chats")
def wa_chats(db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> dict[str, Any]:
    """Recent direct chats to pick from. Asking for it is what makes the collector send the list."""
    conn = _linked_connection(db, ctx.workspace_id)
    _chats_request(str(conn.id))
    chats = _chats_get(str(conn.id))
    if chats is None:
        ready = conn.status == "ready"
        return {"status": "loading" if ready else "waiting_connection", "items": []}
    contacts = db.scalars(select(Contact).where(Contact.workspace_id == ctx.workspace_id, Contact.source == "whatsapp", Contact.external_ref_hash.is_not(None))).all()
    by_hash = {c.external_ref_hash: c for c in contacts}
    items = []
    for ch in chats:
        c = by_hash.get(lookup_hash(ch["ref"]))
        digits = "".join(x for x in ch["ref"].split("@")[0] if x.isdigit())
        items.append(
            {
                "id": _chat_key(ch["ref"]),
                "name": ch["name"] or (f"…{digits[-4:]}" if digits else "Sem nome"),
                "hint": f"…{digits[-4:]}" if ch["ref"].endswith("@c.us") and digits else None,
                "last_at": ch["last_at"],
                "contact_id": str(c.id) if c else None,
                "monitored": bool(c and c.allowed and c.blocked_at is None),
            }
        )
    return {"status": "ready", "items": items}


class MonitorIn(BaseModel):
    chat_id: str = Field(min_length=8, max_length=64)
    confirm: bool = Field(description="Titular confirma que é um contato profissional e autoriza o monitoramento")
    display_name: str | None = Field(None, max_length=120)


@router.post("/integrations/whatsapp/chats/monitor")
def wa_monitor(body: MonitorIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> dict[str, Any]:
    """Start monitoring a chat from the picker: creates (or reuses) the contact and allows it."""
    if not body.confirm:
        raise invalid("Confirme que este é um contato profissional e que você autoriza o monitoramento.", "consent_required")
    conn = _linked_connection(db, ctx.workspace_id)
    chats = _chats_get(str(conn.id)) or []
    chat = next((c for c in chats if _chat_key(c["ref"]) == body.chat_id), None)
    if chat is None:
        raise AppError(404, "chat_not_found", "Conversa não encontrada. Atualize a lista e tente de novo.")
    ref: str = chat["ref"]
    if not ref.endswith("@c.us") and not ref.endswith("@lid"):
        raise invalid("Só conversas individuais podem ser monitoradas.", "not_direct")
    h = lookup_hash(ref)
    c = db.scalar(select(Contact).where(Contact.workspace_id == ctx.workspace_id, Contact.source == "whatsapp", Contact.external_ref_hash == h))
    if c is None:
        name = (body.display_name or chat["name"] or "Contato do WhatsApp").strip()[:120]
        c = Contact(
            workspace_id=ctx.workspace_id,
            display_name=name,
            source="whatsapp",
            external_ref_hash=h,
            external_ref_enc=encrypt(ref, f"{ctx.workspace_id}:contact_ref"),
            professional=True,
        )
        db.add(c)
        db.flush()
        audit(db, ctx.workspace_id, ctx.actor, "contact.created", "contact", c.id, via="whatsapp_picker")
    c.professional = True
    c.allowed = True
    c.allowed_at = utcnow()
    c.blocked_at = None
    c.version += 1
    audit(db, ctx.workspace_id, ctx.actor, "consent.contact_allowed", "contact", c.id, kind="text", via="whatsapp_picker")
    db.commit()
    return {"contact_id": str(c.id), "monitored": True}


# ---------------------------------------------------------------- MCP tokens


class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    scope: Literal["read", "write"] = "read"


@router.get("/integrations/mcp/tokens")
def list_tokens(db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> list[dict[str, Any]]:
    rows = db.scalars(select(ApiToken).where(ApiToken.workspace_id == ctx.workspace_id).order_by(ApiToken.created_at.desc())).all()
    return [{"id": str(t.id), "name": t.name, "scope": t.scope, "created_at": t.created_at, "last_used_at": t.last_used_at, "revoked_at": t.revoked_at} for t in rows]


@router.post("/integrations/mcp/tokens", status_code=201)
def create_token(body: TokenIn, db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> dict[str, Any]:
    require_recent_auth(authed.session)
    raw = "jn_" + body.scope[0] + "_" + new_token(32)
    t = ApiToken(workspace_id=authed.ctx.workspace_id, name=body.name.strip(), token_hash=token_hash(raw), scope=body.scope)
    db.add(t)
    db.flush()
    audit(db, authed.ctx.workspace_id, authed.ctx.actor, "mcp.token_created", "api_token", t.id, scope=body.scope)
    db.commit()
    return {"id": str(t.id), "token": raw, "scope": t.scope, "note": "Copie agora: o token não será exibido novamente."}


@router.delete("/integrations/mcp/tokens/{token_id}", status_code=204)
def revoke_token(token_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> Response:
    t = get_owned(db, ApiToken, token_id, ctx.workspace_id, "Token")
    t.revoked_at = t.revoked_at or utcnow()
    audit(db, ctx.workspace_id, ctx.actor, "mcp.token_revoked", "api_token", t.id)
    db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------- internal (collector)


def signature(key: str, ts: str, nonce: str, method: str, path: str, body: bytes) -> str:
    msg = f"{ts}.{nonce}.{method.upper()}.{path}.{hashlib.sha256(body).hexdigest()}".encode()
    return hmac.new(key.encode(), msg, hashlib.sha256).hexdigest()


async def verify_service(request: Request, db: Session = Depends(db_dep)) -> bytes:
    s = effective()
    # Tokens only: the collector keeps polling while WhatsApp is off, and is told to stay idle.
    if not runtime.wa_tokens_ok(s):
        raise AppError(404, "not_found", "Rota não encontrada.")
    token = request.headers.get("x-junin-service-token", "")
    if not hmac.compare_digest(token, s.wa_service_token):
        raise AppError(401, "invalid_service_token", "Credencial de serviço inválida.")
    ts = request.headers.get("x-junin-timestamp", "")
    nonce = request.headers.get("x-junin-nonce", "")
    sig = request.headers.get("x-junin-signature", "")
    if not ts.isdigit() or abs(time.time() - int(ts)) > s.wa_ingest_max_skew_seconds:
        raise AppError(401, "stale_request", "Requisição fora da janela de tempo.")
    if not 16 <= len(nonce) <= 128:
        raise AppError(401, "invalid_nonce", "Nonce inválido.")
    body = await request.body()
    expected = signature(s.wa_hmac_key, ts, nonce, request.method, request.url.path, body)
    if not hmac.compare_digest(sig, expected):
        raise AppError(401, "invalid_signature", "Assinatura inválida.")
    inserted = db.execute(insert(IngestNonce).values(nonce=nonce, created_at=utcnow()).on_conflict_do_nothing().returning(IngestNonce.nonce)).scalar()
    db.commit()
    if inserted is None:
        raise AppError(409, "replay_detected", "Requisição repetida.")
    return body


def _excluded(c: Contact) -> bool:
    """Blocked, or monitored once and then stopped by the owner: stays out even when monitoring all chats."""
    return c.blocked_at is not None or (not c.allowed and c.allowed_at is not None)


def _contact_for_all_direct(db: Session, ws: uuid.UUID, env: dict[str, Any]) -> Contact | None:
    """ "Monitor all direct chats": the first message from a new chat creates its contact, already monitored.

    Returns None to fall back to the normal checks (invalid envelope, group, or a contact the owner excluded).
    """
    ref = env.get("contact_external_ref")
    if env.get("chat_kind") != "direct" or not isinstance(ref, str) or not (ref.endswith("@c.us") or ref.endswith("@lid")):
        return None
    c = find_contact(db, ws, "whatsapp", ref)
    if c is not None and _excluded(c):
        return None
    if c is None:
        raw_name = env.get("contact_name")
        digits = "".join(x for x in ref.split("@")[0] if x.isdigit())
        name = (raw_name.strip() if isinstance(raw_name, str) else "")[:120] or (f"WhatsApp …{digits[-4:]}" if digits else "Contato do WhatsApp")
        c = Contact(
            workspace_id=ws,
            display_name=name,
            source="whatsapp",
            external_ref_hash=lookup_hash(ref),
            external_ref_enc=encrypt(ref, f"{ws}:contact_ref"),
            professional=True,
        )
        db.add(c)
        db.flush()
        audit(db, ws, "system:collector", "contact.created", "contact", c.id, via="monitor_all_direct")
    if not c.allowed:
        c.allowed = True
        c.allowed_at = utcnow()
        c.version += 1
        audit(db, ws, "system:collector", "consent.contact_allowed", "contact", c.id, kind="text", via="monitor_all_direct")
    return c


def _active_connection(db: Session) -> Connection | None:
    conns = db.scalars(select(Connection).where(Connection.source == "whatsapp_web", Connection.consent_at.is_not(None))).all()
    if len(conns) > 1:
        raise AppError(409, "multiple_connections", "Mais de um workspace com coletor ativo; esta instalação suporta um.")
    return conns[0] if conns else None


@internal.get("/collector/config", dependencies=[Depends(limit("internal", 600))])
def collector_config(_: bytes = Depends(verify_service), db: Session = Depends(db_dep)) -> dict[str, Any]:
    s = effective()
    conn = _active_connection(db)
    if conn is None or s.wa_mode != "web":
        return {"connection_id": None, "desired_state": "stopped", "allowlist": [], "audio_enabled": False, "list_chats": False}
    contacts = db.scalars(select(Contact).where(Contact.workspace_id == conn.workspace_id, Contact.source == "whatsapp", Contact.external_ref_enc.is_not(None))).all()
    allow = [{"ref": decrypt(c.external_ref_enc, f"{c.workspace_id}:contact_ref"), "audio": bool(c.audio_opt_in and s.wa_audio_enabled)} for c in contacts if c.allowed and c.blocked_at is None]
    # In "monitor all" mode the owner's exclusions still hold: blocked contacts and the ones they stopped monitoring.
    blocklist = [decrypt(c.external_ref_enc, f"{c.workspace_id}:contact_ref") for c in contacts if _excluded(c)] if s.wa_monitor_all_direct else []
    return {
        "connection_id": str(conn.id),
        "desired_state": conn.desired_state,
        "allowlist": allow,
        "audio_enabled": s.wa_audio_enabled,
        "max_media_bytes": s.media_max_bytes,
        "max_media_seconds": s.media_max_seconds,
        "list_chats": _chats_requested(str(conn.id)),
        "monitor_all_direct": s.wa_monitor_all_direct,
        "blocklist": blocklist,
        "generated_at": utcnow().isoformat(),
    }


class HeartbeatIn(BaseModel):
    connection_id: uuid.UUID
    status: Literal["awaiting_qr", "connecting", "ready", "degraded", "disconnected", "error", "disabled"]
    error_code: str | None = Field(None, max_length=60)
    adapter_version: str | None = Field(None, max_length=60)
    gap_started_at: datetime | None = None
    gap_ended_at: datetime | None = None
    logged_out: bool = False


@internal.post("/collector/heartbeat", dependencies=[Depends(limit("internal", 600))])
def collector_heartbeat(raw: bytes = Depends(verify_service), db: Session = Depends(db_dep)) -> dict[str, Any]:
    body = HeartbeatIn.model_validate_json(raw)
    conn = db.get(Connection, body.connection_id)
    if conn is None:
        raise AppError(404, "not_found", "Conexão não encontrada.")
    conn.heartbeat_at = utcnow()
    conn.status = body.status
    conn.last_error_code = body.error_code
    conn.adapter_version = body.adapter_version
    if body.gap_started_at:
        conn.gap_started_at = body.gap_started_at
        conn.gap_ended_at = body.gap_ended_at
    elif body.status == "ready" and conn.gap_started_at and conn.gap_ended_at is None:
        # The collector keeps its open gap in memory only; after a restart it is back and
        # reports none, so the gap it can no longer close ends now.
        conn.gap_ended_at = utcnow()
    if body.logged_out and conn.desired_state == "logout":
        conn.desired_state = "stopped"
        conn.status = "disabled"
    if body.status != "awaiting_qr":
        _qr_put(str(conn.id), None)
    db.commit()
    return {"desired_state": conn.desired_state}


class QrIn(BaseModel):
    connection_id: uuid.UUID
    qr: str | None = Field(None, max_length=4000)


@internal.post("/collector/qr", status_code=204)
def collector_qr(raw: bytes = Depends(verify_service), db: Session = Depends(db_dep)) -> Response:
    body = QrIn.model_validate_json(raw)
    conn = db.get(Connection, body.connection_id)
    if conn is None or conn.consent_at is None:
        raise AppError(404, "not_found", "Conexão não encontrada.")
    _qr_put(str(conn.id), body.qr)
    return Response(status_code=204)


class ChatIn(BaseModel):
    ref: str = Field(min_length=6, max_length=200)
    name: str = Field("", max_length=120)
    last_at: datetime | None = None


class ChatsIn(BaseModel):
    connection_id: uuid.UUID
    chats: list[ChatIn] = Field(max_length=200)


@internal.post("/collector/chats", status_code=204, dependencies=[Depends(limit("internal", 600))])
def collector_chats(raw: bytes = Depends(verify_service), db: Session = Depends(db_dep)) -> Response:
    body = ChatsIn.model_validate_json(raw)
    conn = db.get(Connection, body.connection_id)
    if conn is None or conn.consent_at is None or effective().wa_mode != "web":
        raise AppError(404, "not_found", "Conexão não encontrada.")
    if not _chats_requested(str(conn.id)):
        raise AppError(409, "not_requested", "Lista de conversas não solicitada pelo titular.")
    # Defence in depth: the collector already drops groups, broadcasts and status.
    direct = [c for c in body.chats if c.ref.endswith("@c.us") or c.ref.endswith("@lid")]
    _chats_put(str(conn.id), [{"ref": c.ref, "name": c.name.strip(), "last_at": c.last_at.isoformat() if c.last_at else None} for c in direct])
    return Response(status_code=204)


class IngestBatch(BaseModel):
    envelopes: list[dict[str, Any]] = Field(min_length=1, max_length=100)


@internal.post("/ingest/messages", dependencies=[Depends(limit("ingest", 1200))])
def ingest_messages(raw: bytes = Depends(verify_service), db: Session = Depends(db_dep)) -> dict[str, Any]:
    body = IngestBatch.model_validate_json(raw)
    if effective().wa_mode != "web":
        raise AppError(409, "wa_disabled", "WhatsApp desligado nas configurações.")
    conn = _active_connection(db)
    if conn is None:
        raise AppError(409, "collector_not_linked", "Coletor não vinculado pelo titular.")
    monitor_all = effective().wa_monitor_all_direct
    results = []
    for env in body.envelopes:
        contact = _contact_for_all_direct(db, conn.workspace_id, env) if monitor_all else None
        res = ingest_envelope(db, conn.workspace_id, env, connection=conn, contact_override=contact)
        results.append({"external_id": str(env.get("external_id", ""))[:512], **res.as_dict()})
    db.commit()  # success is reported only after commit
    return {"results": results}


@internal.post("/ingest/media")
async def ingest_media(
    request: Request,
    connection_id: uuid.UUID = Form(...),
    external_id: str = Form(..., max_length=512),
    duration_s: int | None = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(db_dep),
) -> dict[str, Any]:
    s = effective()
    data = await file.read(s.media_max_bytes + 1)
    # Signature covers the raw file bytes plus identifiers.
    body_digest = f"{connection_id}|{external_id}|{duration_s or ''}|".encode() + data
    await _verify_media(request, db, body_digest)
    conn = db.get(Connection, connection_id)
    if conn is None or conn.consent_at is None:
        raise AppError(404, "not_found", "Conexão não encontrada.")
    msg = db.scalar(select(Message).where(Message.workspace_id == conn.workspace_id, Message.source_key == f"conn:{conn.id}", Message.external_id == external_id))
    if msg is None:
        raise AppError(404, "message_not_found", "Mensagem não encontrada; envie o envelope antes da mídia.")
    contact = db.get(Contact, msg.contact_id)
    if contact is None or not contact.allowed or not contact.audio_opt_in or msg.kind != "audio":
        raise AppError(403, "audio_not_allowed", "Áudio não autorizado para este contato.")
    try:
        media = store_audio(db, msg, data, duration_s)
    except MediaRejected as exc:
        raise AppError(422, exc.code, "Mídia rejeitada.") from exc
    db.commit()
    return {"media_id": str(media.id), "status": media.transcription_status}


async def _verify_media(request: Request, db: Session, digest_body: bytes) -> None:
    s = effective()
    if s.wa_mode != "web" or not runtime.wa_tokens_ok(s):
        raise AppError(404, "not_found", "Rota não encontrada.")
    if not hmac.compare_digest(request.headers.get("x-junin-service-token", ""), s.wa_service_token):
        raise AppError(401, "invalid_service_token", "Credencial de serviço inválida.")
    ts = request.headers.get("x-junin-timestamp", "")
    nonce = request.headers.get("x-junin-nonce", "")
    if not ts.isdigit() or abs(time.time() - int(ts)) > s.wa_ingest_max_skew_seconds or not 16 <= len(nonce) <= 128:
        raise AppError(401, "stale_request", "Requisição inválida.")
    expected = signature(s.wa_hmac_key, ts, nonce, "POST", request.url.path, digest_body)
    if not hmac.compare_digest(request.headers.get("x-junin-signature", ""), expected):
        raise AppError(401, "invalid_signature", "Assinatura inválida.")
    if db.execute(insert(IngestNonce).values(nonce=nonce, created_at=utcnow()).on_conflict_do_nothing().returning(IngestNonce.nonce)).scalar() is None:
        db.commit()
        raise AppError(409, "replay_detected", "Requisição repetida.")
    db.commit()


# ---------------------------------------------------------------- media (user)


@router.post("/media/{media_id}/retranscribe")
def retranscribe(media_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> dict[str, Any]:
    from junin.models import Media
    from junin.services.media import enqueue_transcription

    m = get_owned(db, Media, media_id, ctx.workspace_id, "Mídia")
    if not effective().transcriber_url:
        raise AppError(409, "transcriber_disabled", "Transcrição local não configurada.")
    if not m.object_key:
        raise AppError(409, "binary_removed", "O áudio original já foi removido pela política de retenção.")
    m.transcription_status = "pending"
    count = db.scalar(select(func.count()).where(Outbox.entity_id == m.id, Outbox.type == "media.transcribe")) or 0
    enqueue_transcription(db, m, count + 1)
    audit(db, ctx.workspace_id, ctx.actor, "media.retranscribe", "media", m.id)
    db.commit()
    return {"status": "pending"}
