"""Auth, preferences, dashboard/briefings, notifications, push, privacy and audit."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from junin.api.deps import Authed, csrf_cookie_name, ctx_dep, current, db_dep, limit, session_cookie_name
from junin.config import get_settings
from junin.errors import AppError, invalid
from junin.models import AuditEvent, Delivery, Notification, PushSubscription, User
from junin.security.crypto import encrypt, lookup_hash
from junin.services import auth as auth_svc
from junin.services import briefing
from junin.services.audit import audit
from junin.services.auth import Ctx, csrf_for, require_recent_auth
from junin.services.common import get_owned, paginate
from junin.services.notifications import notify
from junin.services.preferences import PreferencesData, get_prefs, update_prefs
from junin.services.privacy import export_workspace, purge_contact, purge_workspace_content
from junin.timeutil import utcnow, valid_timezone

router = APIRouter()


# ---------------------------------------------------------------- auth


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    timezone: str
    workspace_id: uuid.UUID
    csrf_token: str
    onboarded: bool
    session_expires_at: datetime


def _me(user: User, sess: Any, tzname: str) -> MeOut:
    return MeOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        timezone=tzname,
        workspace_id=sess.workspace_id,
        csrf_token=csrf_for(sess.id),
        onboarded=user.onboarded_at is not None,
        session_expires_at=sess.expires_at,
    )


def _set_cookies(resp: Response, token: str, csrf: str) -> None:
    s = get_settings()
    max_age = s.session_ttl_hours * 3600
    resp.set_cookie(session_cookie_name(), token, max_age=max_age, httponly=True, secure=s.secure_cookies, samesite="lax", path="/")
    resp.set_cookie(csrf_cookie_name(), csrf, max_age=max_age, httponly=False, secure=s.secure_cookies, samesite="strict", path="/")


@router.post("/auth/login", response_model=MeOut, tags=["auth"], dependencies=[Depends(limit("login", 10))])
def login(body: LoginIn, response: Response, db: Session = Depends(db_dep)) -> MeOut:
    user, sess, token = auth_svc.login(db, body.email, body.password)
    me = _me(user, sess, get_prefs(db, sess.workspace_id).timezone)
    _set_cookies(response, token, me.csrf_token)
    return me


@router.post("/auth/logout", status_code=204, tags=["auth"])
def logout(response: Response, db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> Response:
    auth_svc.logout(db, authed.session)
    resp = Response(status_code=204)
    resp.delete_cookie(session_cookie_name(), path="/")
    resp.delete_cookie(csrf_cookie_name(), path="/")
    return resp


@router.get("/auth/me", response_model=MeOut, tags=["auth"])
def me(db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> MeOut:
    return _me(authed.user, authed.session, authed.ctx.timezone)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


@router.post("/auth/change-password", status_code=204, tags=["auth"], dependencies=[Depends(limit("login", 10))])
def change_password(body: ChangePasswordIn, db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> Response:
    auth_svc.change_password(db, authed.user, authed.session, body.current_password, body.new_password)
    return Response(status_code=204)


class ReauthIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


@router.post("/auth/reauth", status_code=204, tags=["auth"], dependencies=[Depends(limit("login", 10))])
def reauth(body: ReauthIn, db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> Response:
    auth_svc.reauthenticate(db, authed.user, authed.session, body.password)
    return Response(status_code=204)


class OnboardingIn(BaseModel):
    timezone: str
    display_name: str | None = Field(None, min_length=1, max_length=120)
    accept_privacy_terms: bool


@router.post("/onboarding/complete", response_model=MeOut, tags=["auth"])
def complete_onboarding(body: OnboardingIn, db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> MeOut:
    if not body.accept_privacy_terms:
        raise invalid("É preciso confirmar que leu como o Junin trata os dados.", "consent_required")
    if not valid_timezone(body.timezone):
        raise invalid("Fuso horário inválido.")
    prefs = get_prefs(db, authed.ctx.workspace_id)
    from junin.models import Preferences

    row = db.get(Preferences, authed.ctx.workspace_id)
    update_prefs(db, authed.ctx.workspace_id, {"timezone": body.timezone}, row.version if row else 1)
    user = authed.user
    user.timezone = body.timezone
    if body.display_name:
        user.display_name = body.display_name.strip()
    user.onboarded_at = utcnow()
    audit(db, authed.ctx.workspace_id, authed.ctx.actor, "onboarding.completed")
    db.commit()
    _ = prefs
    return _me(user, authed.session, body.timezone)


# ---------------------------------------------------------------- preferences


class PreferencesOut(PreferencesData):
    version: int


@router.get("/preferences", response_model=PreferencesOut, tags=["preferences"])
def get_preferences(db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> PreferencesOut:
    from junin.models import Preferences

    row = db.get(Preferences, ctx.workspace_id)
    return PreferencesOut(**get_prefs(db, ctx.workspace_id).model_dump(), version=row.version if row else 1)


class PreferencesPatch(BaseModel):
    version: int
    data: dict[str, Any]


@router.patch("/preferences", response_model=PreferencesOut, tags=["preferences"])
def patch_preferences(body: PreferencesPatch, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> PreferencesOut:
    unknown = set(body.data) - set(PreferencesData.model_fields)
    if unknown:
        raise invalid(f"Campos desconhecidos: {', '.join(sorted(unknown))}.")
    try:
        data, version = update_prefs(db, ctx.workspace_id, body.data, body.version)
    except ValueError as exc:
        raise invalid(str(exc).split("\n")[0][:300]) from exc
    audit(db, ctx.workspace_id, ctx.actor, "preferences.updated")
    db.commit()
    return PreferencesOut(**data.model_dump(), version=version)


# ---------------------------------------------------------------- dashboard


@router.get("/dashboard", tags=["dashboard"])
def dashboard(db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> dict[str, Any]:
    from junin.models import Alert

    data = briefing.build(db, ctx)
    data["unread_alerts"] = db.scalar(select(func.count()).where(Alert.workspace_id == ctx.workspace_id, Alert.state == "unread")) or 0
    data["unread_notifications"] = db.scalar(select(func.count()).where(Notification.workspace_id == ctx.workspace_id, Notification.read_at.is_(None))) or 0
    return data


@router.get("/briefings", tags=["dashboard"])
def get_briefing(day: str | None = Query(None, alias="date"), db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> dict[str, Any]:
    parsed: date | None = None
    if day:
        try:
            parsed = date.fromisoformat(day)
        except ValueError as exc:
            raise invalid("Data inválida (use AAAA-MM-DD).") from exc
    return briefing.build(db, ctx, parsed)


# ---------------------------------------------------------------- notifications


class NotificationOut(BaseModel):
    id: uuid.UUID
    event_id: str
    kind: str
    title: str
    body: str | None
    priority: str
    link: str | None
    read_at: datetime | None
    created_at: datetime
    deliveries: list[dict[str, Any]]


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    next_cursor: str | None
    unread: int


@router.get("/notifications", response_model=NotificationPage, tags=["notifications"])
def get_notifications(
    unread_only: bool = False, cursor: str | None = None, limit_: int | None = Query(None, alias="limit"), db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)
) -> NotificationPage:
    stmt = select(Notification).where(Notification.workspace_id == ctx.workspace_id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    rows, nxt = paginate(db, stmt, Notification.created_at, Notification.id, cursor, limit_)
    items = []
    for n in rows:
        ds = db.scalars(select(Delivery).where(Delivery.notification_id == n.id, Delivery.workspace_id == ctx.workspace_id)).all()
        items.append(
            NotificationOut(
                id=n.id,
                event_id=n.event_id,
                kind=n.kind,
                title=n.title,
                body=n.body,
                priority=n.priority,
                link=n.link,
                read_at=n.read_at,
                created_at=n.created_at,
                deliveries=[{"channel": d.channel, "status": d.status, "attempt": d.attempt, "last_error_code": d.last_error_code} for d in ds],
            )
        )
    unread = db.scalar(select(func.count()).where(Notification.workspace_id == ctx.workspace_id, Notification.read_at.is_(None))) or 0
    return NotificationPage(items=items, next_cursor=nxt, unread=unread)


@router.post("/notifications/{notification_id}/read", status_code=204, tags=["notifications"])
def read_notification(notification_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> Response:
    n = get_owned(db, Notification, notification_id, ctx.workspace_id, "Notificação")
    n.read_at = n.read_at or utcnow()
    db.commit()
    return Response(status_code=204)


@router.post("/notifications/read-all", status_code=204, tags=["notifications"])
def read_all(db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> Response:
    db.execute(update(Notification).where(Notification.workspace_id == ctx.workspace_id, Notification.read_at.is_(None)).values(read_at=utcnow()))
    db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------- web push


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=10, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class SubscriptionIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)
    keys: PushKeys


@router.get("/push/config", tags=["push"])
def push_config(ctx: Ctx = Depends(ctx_dep)) -> dict[str, Any]:
    s = get_settings()
    return {"enabled": s.push_configured, "vapid_public_key": s.vapid_public_key if s.push_configured else None}


@router.post("/push/subscriptions", status_code=201, tags=["push"])
def add_subscription(body: SubscriptionIn, request: Request, db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> dict[str, Any]:
    s = get_settings()
    if not s.push_configured:
        raise AppError(503, "push_disabled", "Notificações push não estão configuradas no servidor.")
    if not body.endpoint.startswith("https://") and s.is_production:
        raise invalid("Endpoint de push inválido.")
    ws = authed.ctx.workspace_id
    h = lookup_hash(body.endpoint)
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint_hash == h))
    aad = f"{ws}:push"
    if sub is not None and sub.workspace_id != ws:
        raise AppError(409, "subscription_conflict", "Assinatura pertence a outra conta.")
    if sub is None:
        sub = PushSubscription(workspace_id=ws, user_id=authed.user.id, endpoint_hash=h, endpoint_enc="", p256dh_enc="", auth_enc="")
        db.add(sub)
    sub.endpoint_enc = encrypt(body.endpoint, aad) or ""
    sub.p256dh_enc = encrypt(body.keys.p256dh, aad) or ""
    sub.auth_enc = encrypt(body.keys.auth, aad) or ""
    sub.user_agent = (request.headers.get("user-agent") or "")[:200]
    sub.revoked_at = None
    db.flush()
    audit(db, ws, authed.ctx.actor, "push.subscribed", "push_subscription", sub.id)
    db.commit()
    return {"id": str(sub.id)}


@router.get("/push/subscriptions", tags=["push"])
def list_subscriptions(db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> list[dict[str, Any]]:
    subs = db.scalars(select(PushSubscription).where(PushSubscription.workspace_id == ctx.workspace_id, PushSubscription.revoked_at.is_(None))).all()
    return [{"id": str(s.id), "user_agent": s.user_agent, "created_at": s.created_at.isoformat(), "last_success_at": s.last_success_at.isoformat() if s.last_success_at else None} for s in subs]


@router.delete("/push/subscriptions/{sub_id}", status_code=204, tags=["push"])
def delete_subscription(sub_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> Response:
    sub = get_owned(db, PushSubscription, sub_id, ctx.workspace_id, "Assinatura")
    db.delete(sub)
    audit(db, ctx.workspace_id, ctx.actor, "push.unsubscribed", "push_subscription", sub_id)
    db.commit()
    return Response(status_code=204)


@router.post("/push/test", tags=["push"], dependencies=[Depends(limit("push_test", 5))])
def push_test(db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> dict[str, Any]:
    s = get_settings()
    if not s.push_configured:
        raise AppError(503, "push_disabled", "Notificações push não estão configuradas no servidor.")
    n = notify(db, ctx.workspace_id, f"test:{uuid.uuid4()}", "test", "Teste de notificação", "Se você recebeu, o push está funcionando.", "high", channels=["in_app", "web_push"], critical=True)
    db.commit()
    count = db.scalar(select(func.count()).where(Delivery.notification_id == n.id, Delivery.channel == "web_push")) if n else 0
    return {"notification_id": str(n.id) if n else None, "push_deliveries": count, "note": "Envio aceito para a fila; confirme no aparelho."}


# ---------------------------------------------------------------- privacy & audit


@router.get("/privacy/export", tags=["privacy"], dependencies=[Depends(limit("export", 3, 3600))])
def privacy_export(db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> JSONResponse:
    require_recent_auth(authed.session)
    data = export_workspace(db, authed.ctx)
    db.commit()
    filename = f"junin-export-{utcnow().strftime('%Y%m%d-%H%M')}.json"
    return JSONResponse(data, headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})


class DeleteIn(BaseModel):
    scope: str = Field(pattern="^(contact|all_content)$")
    contact_id: uuid.UUID | None = None
    confirm_text: str


@router.post("/privacy/delete", tags=["privacy"])
def privacy_delete(body: DeleteIn, db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> dict[str, Any]:
    require_recent_auth(authed.session)
    if body.confirm_text.strip().upper() != "EXCLUIR":
        raise invalid("Digite EXCLUIR para confirmar.", "confirmation_required")
    if body.scope == "contact":
        from junin.models import Contact

        c = get_owned(db, Contact, body.contact_id, authed.ctx.workspace_id, "Contato")
        counts = purge_contact(db, authed.ctx, c)
        db.commit()
        return {"deleted": "contact", **counts}
    purge_workspace_content(db, authed.ctx)
    db.commit()
    return {"deleted": "all_content"}


class AuditOut(BaseModel):
    id: uuid.UUID
    actor: str
    action: str
    entity_type: str | None
    entity_id: str | None
    outcome: str
    created_at: datetime


class AuditPage(BaseModel):
    items: list[AuditOut]
    next_cursor: str | None


@router.get("/audit", response_model=AuditPage, tags=["privacy"])
def get_audit(cursor: str | None = None, limit_: int | None = Query(None, alias="limit"), db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> AuditPage:
    stmt = select(AuditEvent).where(AuditEvent.workspace_id == ctx.workspace_id)
    rows, nxt = paginate(db, stmt, AuditEvent.created_at, AuditEvent.id, cursor, limit_)
    return AuditPage(
        items=[AuditOut(id=a.id, actor=a.actor, action=a.action, entity_type=a.entity_type, entity_id=a.entity_id, outcome=a.outcome, created_at=a.created_at) for a in rows], next_cursor=nxt
    )
