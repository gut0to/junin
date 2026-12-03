"""Alert inbox, obligation review and memory corrections (R05/R10/R11)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from junin.api.deps import ctx_dep, db_dep, encode_cursor
from junin.errors import AppError, invalid
from junin.intelligence.pipeline import mark_obligation
from junin.models import Alert, CalendarEvent, Contact, Evidence, Feedback, MemoryFact, Message, Obligation, Task
from junin.modules.events import EventIn, create_event
from junin.modules.tasks import TaskIn, create_task
from junin.security.crypto import decrypt
from junin.services.audit import audit
from junin.services.auth import Ctx
from junin.services.common import check_version, get_owned, paginate
from junin.timeutil import utcnow

router = APIRouter(tags=["inbox"])
ACTIVE_ALERT = ("unread", "read", "snoozed")


class EvidenceOut(BaseModel):
    message_id: uuid.UUID | None
    excerpt: str | None
    occurred_at: datetime | None
    direction: str | None
    available: bool


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    obligation_id: uuid.UUID | None
    contact_id: uuid.UUID | None
    category: str
    priority: int
    band: str
    confidence: float
    needs_review: bool
    title: str
    summary: str | None
    state: str
    snooze_until: datetime | None
    count: int
    last_event_at: datetime
    engine: str
    created_at: datetime
    contact_name: str | None = None


class AlertDetail(AlertOut):
    evidence: list[EvidenceOut] = Field(default_factory=list)
    obligation: dict[str, object] | None = None


class AlertPage(BaseModel):
    items: list[AlertOut]
    next_cursor: str | None
    unread: int


class SnoozeIn(BaseModel):
    minutes: int = Field(ge=5, le=60 * 24 * 30)


class FeedbackIn(BaseModel):
    type: Literal["irrelevant", "incorrect", "important", "corrected"]
    correction: str | None = Field(None, max_length=1000)


def _unsnooze(db: Session, ws: uuid.UUID) -> None:
    db.execute(update(Alert).where(Alert.workspace_id == ws, Alert.state == "snoozed", Alert.snooze_until <= utcnow()).values(state="unread", snooze_until=None))


def _alert_out(db: Session, a: Alert, cls: type[AlertOut] = AlertOut) -> AlertOut:
    out = cls.model_validate(a)
    if a.contact_id:
        c = db.get(Contact, a.contact_id)
        out.contact_name = c.display_name if c else None
    return out


def evidence_for(db: Session, ws: uuid.UUID, obligation_id: uuid.UUID) -> list[EvidenceOut]:
    rows = db.scalars(select(Evidence).where(Evidence.workspace_id == ws, Evidence.obligation_id == obligation_id).order_by(Evidence.source_timestamp)).all()
    out = []
    for e in rows:
        msg = db.get(Message, e.message_id) if e.message_id else None
        contact = db.get(Contact, msg.contact_id) if msg else None
        visible = bool(msg and contact and contact.allowed and msg.deleted_at is None)
        out.append(
            EvidenceOut(
                message_id=e.message_id if visible else None,
                excerpt=decrypt(e.excerpt_enc, f"{ws}:evidence") if (visible and e.excerpt_enc) else None,
                occurred_at=e.source_timestamp,
                direction=msg.direction if msg else None,
                available=visible,
            )
        )
    return out


def obligation_dict(o: Obligation) -> dict[str, object]:
    return {
        "id": str(o.id),
        "topic": o.topic,
        "kind": o.kind,
        "actor": o.actor,
        "speech_act": o.speech_act,
        "status": o.status,
        "summary": o.summary,
        "due_at": o.due_at.isoformat() if o.due_at else None,
        "due_date": o.due_date.isoformat() if o.due_date else None,
        "deadline_text": o.deadline_text,
        "confidence": o.confidence,
        "needs_review": o.needs_review,
        "contact_id": str(o.contact_id) if o.contact_id else None,
        "priority_score": o.priority_score,
        "engine": o.engine,
        "revision": o.revision,
        "created_at": o.created_at.isoformat(),
        "waiting_since": o.waiting_since.isoformat() if o.waiting_since else None,
    }


def list_alerts(
    db: Session, ctx: Ctx, state: str = "active", band: str | None = None, contact_id: uuid.UUID | None = None, cursor: str | None = None, limit: int | None = None
) -> tuple[list[Alert], str | None]:
    _unsnooze(db, ctx.workspace_id)
    stmt = select(Alert).where(Alert.workspace_id == ctx.workspace_id)
    if state == "active":
        stmt = stmt.where(Alert.state.in_(["unread", "read"]))
    elif state in ("unread", "read", "snoozed", "resolved", "archived"):
        stmt = stmt.where(Alert.state == state)
    elif state != "all":
        raise invalid("Estado inválido.")
    if band:
        stmt = stmt.where(Alert.band == band)
    if contact_id:
        stmt = stmt.where(Alert.contact_id == contact_id)
    return paginate(db, stmt, Alert.last_event_at, Alert.id, cursor, limit)


@router.get("/alerts", response_model=AlertPage)
def get_alerts(
    state: str = "active",
    band: Literal["critical", "high", "moderate", "low"] | None = None,
    contact_id: uuid.UUID | None = None,
    cursor: str | None = None,
    limit: int | None = None,
    db: Session = Depends(db_dep),
    ctx: Ctx = Depends(ctx_dep),
) -> AlertPage:
    rows, nxt = list_alerts(db, ctx, state, band, contact_id, cursor, limit)
    unread = db.scalar(select(func.count()).where(Alert.workspace_id == ctx.workspace_id, Alert.state == "unread")) or 0
    db.commit()
    return AlertPage(items=[_alert_out(db, a) for a in rows], next_cursor=nxt, unread=unread)


@router.get("/alerts/{alert_id}", response_model=AlertDetail)
def get_alert(alert_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> AlertDetail:
    a = get_owned(db, Alert, alert_id, ctx.workspace_id, "Alerta")
    out = _alert_out(db, a, AlertDetail)
    assert isinstance(out, AlertDetail)
    if a.obligation_id:
        o = db.get(Obligation, a.obligation_id)
        if o:
            out.obligation = obligation_dict(o)
            out.evidence = evidence_for(db, ctx.workspace_id, o.id)
    return out


def _transition(db: Session, ctx: Ctx, alert_id: uuid.UUID, state: str) -> Alert:
    a = get_owned(db, Alert, alert_id, ctx.workspace_id, "Alerta")
    if state == "read" and a.state != "unread":
        return a
    a.state = state
    if state != "snoozed":
        a.snooze_until = None
    audit(db, ctx.workspace_id, ctx.actor, f"alert.{state}", "alert", a.id)
    return a


def acknowledge(db: Session, ctx: Ctx, alert_id: uuid.UUID) -> Alert:
    return _transition(db, ctx, alert_id, "read")


@router.post("/alerts/{alert_id}/read", response_model=AlertOut)
def read_alert(alert_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> AlertOut:
    a = _transition(db, ctx, alert_id, "read")
    db.commit()
    return _alert_out(db, a)


@router.post("/alerts/{alert_id}/snooze", response_model=AlertOut)
def snooze_alert(alert_id: uuid.UUID, body: SnoozeIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> AlertOut:
    a = get_owned(db, Alert, alert_id, ctx.workspace_id, "Alerta")
    if a.state not in ACTIVE_ALERT:
        raise AppError(409, "invalid_state", "Somente alertas ativos podem ser adiados.")
    a.state = "snoozed"
    a.snooze_until = utcnow() + timedelta(minutes=body.minutes)
    audit(db, ctx.workspace_id, ctx.actor, "alert.snoozed", "alert", a.id)
    db.commit()
    return _alert_out(db, a)


@router.post("/alerts/{alert_id}/resolve", response_model=AlertOut)
def resolve_alert(alert_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> AlertOut:
    a = _transition(db, ctx, alert_id, "resolved")
    if a.obligation_id:
        o = db.get(Obligation, a.obligation_id)
        if o:
            mark_obligation(db, o, "resolved")
    db.commit()
    return _alert_out(db, a)


@router.post("/alerts/{alert_id}/archive", response_model=AlertOut)
def archive_alert(alert_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> AlertOut:
    a = _transition(db, ctx, alert_id, "archived")
    db.commit()
    return _alert_out(db, a)


@router.post("/alerts/{alert_id}/feedback", response_model=AlertOut)
def alert_feedback(alert_id: uuid.UUID, body: FeedbackIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> AlertOut:
    a = get_owned(db, Alert, alert_id, ctx.workspace_id, "Alerta")
    db.add(Feedback(workspace_id=ctx.workspace_id, entity_type="alert", entity_id=a.id, type=body.type, correction=body.correction))
    o = db.get(Obligation, a.obligation_id) if a.obligation_id else None
    if body.type in ("irrelevant", "incorrect"):
        a.state = "archived"
        if o:
            mark_obligation(db, o, "dismissed")
    elif body.type == "important" and o:
        o.user_override = True
    elif body.type == "corrected" and o:
        o.user_override = True
        if body.correction:
            o.summary = f"Correção do titular: {body.correction}"[:600]
            a.summary = o.summary
    audit(db, ctx.workspace_id, ctx.actor, "alert.feedback", "alert", a.id, kind=body.type)
    db.commit()
    return _alert_out(db, a)


# ---------------------------------------------------------------- obligations


class ObligationPage(BaseModel):
    items: list[dict[str, object]]
    next_cursor: str | None


class ConfirmIn(BaseModel):
    create: Literal["none", "task", "event"] = "none"
    title: str | None = Field(None, max_length=300)
    start_at: datetime | None = None
    end_at: datetime | None = None
    due_date: date | None = None
    due_at: datetime | None = None


@router.get("/obligations", response_model=ObligationPage)
def get_obligations(
    status: str | None = Query(None, description="all ou proposed,open,waiting,resolution_suggested,resolved,dismissed (separados por vírgula)"),
    kind: str | None = None,
    actor: Literal["owner", "contact", "unknown"] | None = None,
    contact_id: uuid.UUID | None = None,
    cursor: str | None = None,
    limit: int | None = None,
    db: Session = Depends(db_dep),
    ctx: Ctx = Depends(ctx_dep),
) -> ObligationPage:
    stmt = select(Obligation).where(Obligation.workspace_id == ctx.workspace_id)
    statuses = [s.strip() for s in (status or "").split(",") if s.strip()]
    if statuses and "all" not in statuses:
        stmt = stmt.where(Obligation.status.in_(statuses))
    if kind:
        stmt = stmt.where(Obligation.kind == kind)
    if actor:
        stmt = stmt.where(Obligation.actor == actor)
    if contact_id:
        stmt = stmt.where(Obligation.contact_id == contact_id)
    rows, nxt = paginate(db, stmt, Obligation.updated_at, Obligation.id, cursor, limit)
    items = []
    for o in rows:
        d = obligation_dict(o)
        c = db.get(Contact, o.contact_id) if o.contact_id else None
        d["contact_name"] = c.display_name if c else None
        items.append(d)
    return ObligationPage(items=items, next_cursor=nxt)


@router.get("/obligations/{obligation_id}")
def get_obligation(obligation_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> dict[str, object]:
    o = get_owned(db, Obligation, obligation_id, ctx.workspace_id, "Obrigação")
    d = obligation_dict(o)
    d["evidence"] = [e.model_dump(mode="json") for e in evidence_for(db, ctx.workspace_id, o.id)]
    return d


@router.post("/obligations/{obligation_id}/confirm")
def confirm_obligation(obligation_id: uuid.UUID, body: ConfirmIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> dict[str, object]:
    o = get_owned(db, Obligation, obligation_id, ctx.workspace_id, "Obrigação")
    if o.status in ("resolved", "dismissed"):
        raise AppError(409, "invalid_state", "Item já encerrado.")
    created: dict[str, object] = {}
    if o.status == "resolution_suggested":
        mark_obligation(db, o, "resolved")
    else:
        o.status = "waiting" if o.actor == "contact" else "open"
        o.user_override = True
        o.needs_review = False
        o.revision += 1
        if o.status == "waiting" and o.waiting_since is None:
            o.waiting_since = utcnow()
    title = (body.title or o.topic or "Item confirmado").strip()[:300]
    existing_task = db.scalar(select(Task.id).where(Task.workspace_id == ctx.workspace_id, Task.obligation_id == o.id)) if body.create == "task" else None
    if existing_task is not None:
        created = {"task_id": str(existing_task)}  # idempotent: one task per obligation
    elif body.create == "task":
        t = create_task(
            db,
            ctx,
            TaskIn(
                title=title,
                contact_id=o.contact_id,
                due_at=body.due_at or o.due_at,
                due_date=None if (body.due_at or o.due_at) else (body.due_date or o.due_date),
                priority="high" if o.priority_score >= 70 else "normal",
            ),
            origin="inferred",
            obligation_id=o.id,
        )
        created = {"task_id": str(t.id)}
    elif body.create == "event":
        start = body.start_at or o.due_at
        if start is None:
            raise invalid("Informe início e fim da reunião: não há horário confirmado na conversa.", "event_time_required")
        end = body.end_at or start + timedelta(hours=1)
        e = create_event(db, ctx, EventIn(title=title, start_at=start, end_at=end, contact_id=o.contact_id, status="confirmed"), obligation_id=o.id)
        created = {"event_id": str(e.id)}
        mark_obligation(db, o, "resolved")
    audit(db, ctx.workspace_id, ctx.actor, "obligation.confirmed", "obligation", o.id, kind=body.create)
    db.commit()
    return {"obligation": obligation_dict(o), **created}


@router.post("/obligations/{obligation_id}/reject")
def reject_obligation(obligation_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> dict[str, object]:
    o = get_owned(db, Obligation, obligation_id, ctx.workspace_id, "Obrigação")
    mark_obligation(db, o, "dismissed")
    db.add(Feedback(workspace_id=ctx.workspace_id, entity_type="obligation", entity_id=o.id, type="incorrect"))
    audit(db, ctx.workspace_id, ctx.actor, "obligation.rejected", "obligation", o.id)
    db.commit()
    return obligation_dict(o)


@router.post("/obligations/{obligation_id}/resolve")
def resolve_obligation(obligation_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> dict[str, object]:
    o = get_owned(db, Obligation, obligation_id, ctx.workspace_id, "Obrigação")
    mark_obligation(db, o, "resolved")
    audit(db, ctx.workspace_id, ctx.actor, "obligation.resolved", "obligation", o.id)
    db.commit()
    return obligation_dict(o)


# ---------------------------------------------------------------- memory


class MemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    contact_id: uuid.UUID | None
    project_id: uuid.UUID | None
    fact: str
    source_type: str
    source_id: uuid.UUID | None
    confidence: float
    observed_at: datetime
    expires_at: datetime | None
    status: str
    user_override: bool
    version: int


class MemoryIn(BaseModel):
    fact: str = Field(min_length=1, max_length=1000)
    contact_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None


class MemoryPatch(BaseModel):
    version: int
    fact: str | None = Field(None, min_length=1, max_length=1000)
    status: Literal["confirmed", "rejected", "inferred"] | None = None


@router.get("/memory", response_model=list[MemoryOut])
def get_memory(contact_id: uuid.UUID | None = None, status: str | None = None, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> list[MemoryOut]:
    stmt = select(MemoryFact).where(MemoryFact.workspace_id == ctx.workspace_id)
    if contact_id:
        stmt = stmt.where(MemoryFact.contact_id == contact_id)
    if status:
        stmt = stmt.where(MemoryFact.status == status)
    return [MemoryOut.model_validate(f) for f in db.scalars(stmt.order_by(MemoryFact.observed_at.desc()).limit(200))]


@router.post("/memory", response_model=MemoryOut, status_code=201)
def post_memory(body: MemoryIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> MemoryOut:
    if body.contact_id:
        get_owned(db, Contact, body.contact_id, ctx.workspace_id, "Contato")
    from junin.models import Project

    if body.project_id:
        get_owned(db, Project, body.project_id, ctx.workspace_id, "Projeto")
    f = MemoryFact(
        workspace_id=ctx.workspace_id, contact_id=body.contact_id, project_id=body.project_id, fact=body.fact.strip(), source_type="user", confidence=1.0, status="confirmed", user_override=True
    )
    db.add(f)
    db.flush()
    audit(db, ctx.workspace_id, ctx.actor, "memory.created", "memory", f.id)
    db.commit()
    return MemoryOut.model_validate(f)


@router.patch("/memory/{fact_id}", response_model=MemoryOut)
def patch_memory(fact_id: uuid.UUID, body: MemoryPatch, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> MemoryOut:
    f = get_owned(db, MemoryFact, fact_id, ctx.workspace_id, "Memória")
    check_version(f, body.version)
    if body.fact is not None:
        f.fact = body.fact.strip()
    if body.status is not None:
        f.status = body.status
    f.user_override = True
    audit(db, ctx.workspace_id, ctx.actor, "memory.corrected", "memory", f.id)
    db.commit()
    return MemoryOut.model_validate(f)


@router.delete("/memory/{fact_id}", status_code=204)
def delete_memory(fact_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> None:
    f = get_owned(db, MemoryFact, fact_id, ctx.workspace_id, "Memória")
    db.delete(f)
    audit(db, ctx.workspace_id, ctx.actor, "memory.deleted", "memory", fact_id)
    db.commit()


_ = (CalendarEvent, encode_cursor)
