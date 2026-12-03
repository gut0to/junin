"""Contacts, explicit monitoring consent, revocation, blocking and history (R11/R15)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from junin.api.deps import Authed, ctx_dep, current, db_dep
from junin.errors import AppError, invalid
from junin.models import Contact, Media, MemoryFact, Message, Note, Obligation, Project, ProjectContact, Task
from junin.security.crypto import decrypt, encrypt, lookup_hash
from junin.services import semantic
from junin.services.audit import audit
from junin.services.auth import Ctx, require_recent_auth
from junin.services.common import check_version, get_owned, paginate
from junin.services.privacy import purge_contact
from junin.timeutil import utcnow, valid_timezone

router = APIRouter(tags=["contacts"])


class ContactIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=160)
    phone: str | None = Field(None, max_length=40, description="Telefone com DDI, ex.: +55 11 99999-0000")
    external_ref: str | None = Field(None, max_length=512, description="Identificador técnico da origem (avançado)")
    professional: bool = True
    priority: int = Field(0, ge=0, le=10)
    timezone: str | None = None
    notes: str | None = Field(None, max_length=5000)


class ContactPatch(BaseModel):
    version: int
    display_name: str | None = Field(None, min_length=1, max_length=160)
    professional: bool | None = None
    priority: int | None = Field(None, ge=0, le=10)
    timezone: str | None = None
    notes: str | None = Field(None, max_length=5000)


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    display_name: str
    source: str
    allowed: bool
    allowed_at: datetime | None
    blocked_at: datetime | None
    professional: bool
    priority: int
    timezone: str | None
    audio_opt_in: bool
    notes: str | None
    version: int
    created_at: datetime
    ref_hint: str | None = None
    open_obligations: int = 0
    last_message_at: datetime | None = None


class ContactPage(BaseModel):
    items: list[ContactOut]
    next_cursor: str | None


class AllowIn(BaseModel):
    audio_opt_in: bool = False
    confirm: bool = Field(description="O titular confirma que deseja monitorar este contato profissional")


class MessageOut(BaseModel):
    id: uuid.UUID
    contact_id: uuid.UUID
    direction: str
    occurred_at: datetime
    kind: str
    body: str | None
    source: str
    transcription_status: str | None = None


class MessagePage(BaseModel):
    items: list[MessageOut]
    next_cursor: str | None


def phone_to_ref(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if not 10 <= len(digits) <= 15:
        raise invalid("Telefone inválido: informe DDI + DDD + número.")
    return f"{digits}@c.us"


def to_out(db: Session, c: Contact) -> ContactOut:
    out = ContactOut.model_validate(c)
    if c.external_ref_enc:
        ref = decrypt(c.external_ref_enc, f"{c.workspace_id}:contact_ref") or ""
        digits = re.sub(r"\D", "", ref.split("@")[0])
        out.ref_hint = f"…{digits[-4:]}" if digits else "…"
    out.open_obligations = (
        db.scalar(select(func.count()).where(Obligation.contact_id == c.id, Obligation.workspace_id == c.workspace_id, Obligation.status.in_(["proposed", "open", "waiting", "resolution_suggested"])))
        or 0
    )
    out.last_message_at = db.scalar(select(func.max(Message.occurred_at)).where(Message.contact_id == c.id, Message.workspace_id == c.workspace_id))
    return out


def message_out(db: Session, m: Message) -> MessageOut:
    media = db.scalar(select(Media).where(Media.message_id == m.id, Media.workspace_id == m.workspace_id))
    return MessageOut(
        id=m.id,
        contact_id=m.contact_id,
        direction=m.direction,
        occurred_at=m.occurred_at,
        kind=m.kind,
        source=m.source,
        body=decrypt(m.body_enc, f"{m.workspace_id}:message") if m.body_enc else None,
        transcription_status=media.transcription_status if media else None,
    )


def create_contact(db: Session, ctx: Ctx, data: ContactIn) -> Contact:
    ref = data.external_ref or (phone_to_ref(data.phone) if data.phone else None)
    if data.timezone and not valid_timezone(data.timezone):
        raise invalid("Fuso horário inválido.")
    c = Contact(
        workspace_id=ctx.workspace_id,
        display_name=data.display_name.strip(),
        source="whatsapp" if ref else "manual",
        external_ref_hash=lookup_hash(ref) if ref else None,
        external_ref_enc=encrypt(ref, f"{ctx.workspace_id}:contact_ref") if ref else None,
        professional=data.professional,
        priority=data.priority,
        timezone=data.timezone,
        notes=data.notes,
    )
    if ref and db.scalar(select(Contact.id).where(Contact.workspace_id == ctx.workspace_id, Contact.source == "whatsapp", Contact.external_ref_hash == c.external_ref_hash)):
        raise AppError(409, "contact_exists", "Já existe um contato com este número.")
    db.add(c)
    db.flush()
    audit(db, ctx.workspace_id, ctx.actor, "contact.created", "contact", c.id)
    return c


@router.get("/contacts", response_model=ContactPage)
def get_contacts(
    q: str | None = Query(None, max_length=120),
    allowed: bool | None = None,
    cursor: str | None = None,
    limit: int | None = None,
    db: Session = Depends(db_dep),
    ctx: Ctx = Depends(ctx_dep),
) -> ContactPage:
    stmt = select(Contact).where(Contact.workspace_id == ctx.workspace_id)
    if q:
        stmt = stmt.where(or_(Contact.display_name.ilike(f"%{q.strip()}%"), Contact.notes.ilike(f"%{q.strip()}%")))
    if allowed is not None:
        stmt = stmt.where(Contact.allowed.is_(allowed))
    rows, nxt = paginate(db, stmt, Contact.created_at, Contact.id, cursor, limit)
    return ContactPage(items=[to_out(db, c) for c in rows], next_cursor=nxt)


@router.post("/contacts", response_model=ContactOut, status_code=201)
def post_contact(data: ContactIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ContactOut:
    c = create_contact(db, ctx, data)
    db.commit()
    return to_out(db, c)


@router.get("/contacts/{contact_id}", response_model=ContactOut)
def get_contact(contact_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ContactOut:
    return to_out(db, get_owned(db, Contact, contact_id, ctx.workspace_id, "Contato"))


@router.patch("/contacts/{contact_id}", response_model=ContactOut)
def patch_contact(contact_id: uuid.UUID, patch: ContactPatch, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ContactOut:
    c = get_owned(db, Contact, contact_id, ctx.workspace_id, "Contato")
    check_version(c, patch.version)
    fields = patch.model_dump(exclude_unset=True, exclude={"version"})
    if fields.get("timezone") and not valid_timezone(fields["timezone"]):
        raise invalid("Fuso horário inválido.")
    for k, v in fields.items():
        if v is None and k in ("display_name", "professional", "priority"):
            continue
        setattr(c, k, v)
    audit(db, ctx.workspace_id, ctx.actor, "contact.updated", "contact", c.id)
    db.commit()
    return to_out(db, c)


@router.delete("/contacts/{contact_id}", status_code=204)
def delete_contact(contact_id: uuid.UUID, db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> None:
    """Permanently delete the contact and all derived data (messages, media, inferences). Requires recent password."""
    require_recent_auth(authed.session)
    c = get_owned(db, Contact, contact_id, authed.ctx.workspace_id, "Contato")
    purge_contact(db, authed.ctx, c)
    db.commit()


@router.post("/contacts/{contact_id}/allow", response_model=ContactOut)
def allow_contact(contact_id: uuid.UUID, body: AllowIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ContactOut:
    if not body.confirm:
        raise invalid("Confirme explicitamente o consentimento para monitorar o contato.", "consent_required")
    c = get_owned(db, Contact, contact_id, ctx.workspace_id, "Contato")
    if not c.professional:
        raise invalid("Somente contatos marcados como profissionais podem ser monitorados.", "not_professional")
    c.allowed = True
    c.allowed_at = utcnow()
    c.blocked_at = None
    c.audio_opt_in = body.audio_opt_in
    c.version += 1
    audit(db, ctx.workspace_id, ctx.actor, "consent.contact_allowed", "contact", c.id, kind="audio" if body.audio_opt_in else "text")
    db.commit()
    return to_out(db, c)


@router.post("/contacts/{contact_id}/revoke", response_model=ContactOut)
def revoke_contact(contact_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ContactOut:
    """Stop future collection and analysis. History is kept until explicitly deleted."""
    c = get_owned(db, Contact, contact_id, ctx.workspace_id, "Contato")
    c.allowed = False
    c.audio_opt_in = False
    c.version += 1
    semantic.drop_contact(db, ctx.workspace_id, c.id)
    audit(db, ctx.workspace_id, ctx.actor, "consent.contact_revoked", "contact", c.id)
    db.commit()
    return to_out(db, c)


@router.post("/contacts/{contact_id}/block", response_model=ContactOut)
def block_contact(contact_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ContactOut:
    c = get_owned(db, Contact, contact_id, ctx.workspace_id, "Contato")
    c.allowed = False
    c.audio_opt_in = False
    c.blocked_at = utcnow()
    c.version += 1
    semantic.drop_contact(db, ctx.workspace_id, c.id)
    audit(db, ctx.workspace_id, ctx.actor, "consent.contact_blocked", "contact", c.id)
    db.commit()
    return to_out(db, c)


@router.get("/contacts/{contact_id}/messages", response_model=MessagePage)
def contact_messages(contact_id: uuid.UUID, cursor: str | None = None, limit: int | None = None, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> MessagePage:
    c = get_owned(db, Contact, contact_id, ctx.workspace_id, "Contato")
    if not c.allowed:
        raise AppError(403, "contact_not_allowed", "O monitoramento deste contato está desativado; o histórico fica oculto até nova autorização ou exclusão.")
    stmt = select(Message).where(Message.workspace_id == ctx.workspace_id, Message.contact_id == c.id, Message.deleted_at.is_(None))
    rows, nxt = paginate(db, stmt, Message.occurred_at, Message.id, cursor, limit)
    audit(db, ctx.workspace_id, ctx.actor, "messages.read", "contact", c.id, count=len(rows))
    db.commit()
    return MessagePage(items=[message_out(db, m) for m in rows], next_cursor=nxt)


@router.get("/messages/{message_id}", response_model=MessageOut)
def get_message(message_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> MessageOut:
    m = get_owned(db, Message, message_id, ctx.workspace_id, "Mensagem")
    c = db.get(Contact, m.contact_id)
    if c is None or not c.allowed or m.deleted_at is not None:
        raise AppError(404, "not_found", "Mensagem não encontrada.")
    return message_out(db, m)


class ContextOut(BaseModel):
    contact: ContactOut
    obligations: list[dict[str, object]]
    tasks: list[dict[str, object]]
    notes: list[dict[str, object]]
    projects: list[dict[str, object]]
    memory: list[dict[str, object]]


@router.get("/contacts/{contact_id}/context", response_model=ContextOut)
def contact_context(contact_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ContextOut:
    c = get_owned(db, Contact, contact_id, ctx.workspace_id, "Contato")
    return ContextOut(**build_context(db, ctx, c))


def build_context(db: Session, ctx: Ctx, c: Contact, limit: int = 20) -> dict[str, object]:
    ws = ctx.workspace_id
    obligations = db.scalars(
        select(Obligation)
        .where(Obligation.workspace_id == ws, Obligation.contact_id == c.id, Obligation.status.in_(["proposed", "open", "waiting", "resolution_suggested"]))
        .order_by(Obligation.updated_at.desc())
        .limit(limit)
    ).all()
    tasks = db.scalars(select(Task).where(Task.workspace_id == ws, Task.contact_id == c.id, Task.status.in_(["open", "in_progress"])).order_by(Task.due_sort).limit(limit)).all()
    notes = db.scalars(select(Note).where(Note.workspace_id == ws, Note.contact_id == c.id, Note.deleted_at.is_(None)).order_by(Note.updated_at.desc()).limit(limit)).all()
    projects = db.scalars(
        select(Project)
        .join(ProjectContact, (ProjectContact.project_id == Project.id) & (ProjectContact.workspace_id == Project.workspace_id))
        .where(ProjectContact.contact_id == c.id, Project.workspace_id == ws)
    ).all()
    memory = db.scalars(
        select(MemoryFact).where(MemoryFact.workspace_id == ws, MemoryFact.contact_id == c.id, MemoryFact.status.in_(("confirmed", "inferred"))).order_by(MemoryFact.observed_at.desc()).limit(limit)
    ).all()
    return {
        "contact": to_out(db, c),
        "obligations": [
            {
                "id": str(o.id),
                "topic": o.topic,
                "kind": o.kind,
                "actor": o.actor,
                "status": o.status,
                "due_at": o.due_at.isoformat() if o.due_at else None,
                "due_date": o.due_date.isoformat() if o.due_date else None,
                "needs_review": o.needs_review,
            }
            for o in obligations
        ],
        "tasks": [
            {
                "id": str(t.id),
                "title": t.title,
                "status": t.status,
                "due_date": t.due_date.isoformat() if t.due_date else None,
                "due_at": t.due_at.isoformat() if t.due_at else None,
                "version": t.version,
            }
            for t in tasks
        ],
        "notes": [{"id": str(n.id), "title": n.title, "tags": n.tags} for n in notes],
        "projects": [{"id": str(p.id), "name": p.name, "status": p.status} for p in projects],
        "memory": [{"id": str(f.id), "title": f.title, "body": f.fact, "kind": f.kind, "status": f.status, "origin": f.origin, "confidence": f.confidence} for f in memory],
    }
