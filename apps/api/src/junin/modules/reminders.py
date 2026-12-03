"""Persistent reminders fired by the server-side scheduler (R09)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from junin import recurrence
from junin.api.deps import ctx_dep, db_dep
from junin.errors import AppError, invalid
from junin.models import CalendarEvent, Reminder, Task
from junin.services.audit import audit
from junin.services.auth import Ctx
from junin.services.common import check_version, get_owned, paginate
from junin.timeutil import utcnow, valid_timezone

router = APIRouter(tags=["reminders"])
Channel = Literal["in_app", "web_push", "grok"]


class ReminderIn(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    schedule_at: datetime
    timezone: str | None = None
    recurrence_rule: str | None = None
    task_id: uuid.UUID | None = None
    event_id: uuid.UUID | None = None
    channels: list[Channel] = Field(default_factory=lambda: list[Channel](["in_app", "web_push"]))
    critical: bool = False

    @field_validator("schedule_at")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("informe data/hora com fuso horário")
        return v


class ReminderPatch(BaseModel):
    version: int
    subject: str | None = Field(None, min_length=1, max_length=300)
    schedule_at: datetime | None = None
    timezone: str | None = None
    recurrence_rule: str | None = None
    channels: list[Channel] | None = None
    critical: bool | None = None


class ReminderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    subject: str
    schedule_at: datetime
    timezone: str
    recurrence_rule: str | None
    task_id: uuid.UUID | None
    event_id: uuid.UUID | None
    status: str
    channels: list[str]
    next_run_at: datetime | None
    snoozed_until: datetime | None
    last_fired_at: datetime | None
    critical: bool
    version: int
    created_at: datetime


class ReminderPage(BaseModel):
    items: list[ReminderOut]
    next_cursor: str | None


class SnoozeIn(BaseModel):
    minutes: int = Field(ge=5, le=60 * 24 * 14)


def initial_next_run(r: Reminder, now: datetime) -> datetime | None:
    if not r.recurrence_rule:
        return r.schedule_at
    if r.schedule_at >= now:
        return r.schedule_at
    return recurrence.next_after(r.schedule_at, r.recurrence_rule, r.timezone, now)


def create_reminder(db: Session, ctx: Ctx, data: ReminderIn, **extra: object) -> Reminder:
    zone = data.timezone or ctx.timezone
    if not valid_timezone(zone):
        raise invalid("Fuso horário inválido.")
    if data.task_id:
        get_owned(db, Task, data.task_id, ctx.workspace_id, "Tarefa")
    if data.event_id:
        get_owned(db, CalendarEvent, data.event_id, ctx.workspace_id, "Evento")
    r = Reminder(
        workspace_id=ctx.workspace_id,
        subject=data.subject.strip(),
        schedule_at=data.schedule_at,
        timezone=zone,
        recurrence_rule=recurrence.normalize(data.recurrence_rule),
        task_id=data.task_id,
        event_id=data.event_id,
        channels=list(dict.fromkeys(["in_app", *data.channels])),
        critical=data.critical,
        **extra,
    )
    r.next_run_at = initial_next_run(r, utcnow())
    if r.next_run_at is None:
        raise invalid("A recorrência não tem ocorrências futuras.")
    db.add(r)
    db.flush()
    audit(db, ctx.workspace_id, ctx.actor, "reminder.created", "reminder", r.id)
    return r


@router.get("/reminders", response_model=ReminderPage)
def get_reminders(status: str | None = "active", cursor: str | None = None, limit: int | None = None, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ReminderPage:
    stmt = select(Reminder).where(Reminder.workspace_id == ctx.workspace_id)
    if status:
        stmt = stmt.where(Reminder.status == status)
    rows, nxt = paginate(db, stmt, Reminder.created_at, Reminder.id, cursor, limit)
    return ReminderPage(items=[ReminderOut.model_validate(r) for r in rows], next_cursor=nxt)


@router.post("/reminders", response_model=ReminderOut, status_code=201)
def post_reminder(data: ReminderIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ReminderOut:
    r = create_reminder(db, ctx, data)
    db.commit()
    return ReminderOut.model_validate(r)


@router.get("/reminders/{reminder_id}", response_model=ReminderOut)
def get_reminder(reminder_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ReminderOut:
    return ReminderOut.model_validate(get_owned(db, Reminder, reminder_id, ctx.workspace_id, "Lembrete"))


@router.patch("/reminders/{reminder_id}", response_model=ReminderOut)
def patch_reminder(reminder_id: uuid.UUID, patch: ReminderPatch, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ReminderOut:
    r = get_owned(db, Reminder, reminder_id, ctx.workspace_id, "Lembrete")
    check_version(r, patch.version)
    fields = patch.model_dump(exclude_unset=True, exclude={"version"})
    if "schedule_at" in fields and fields["schedule_at"] is not None and fields["schedule_at"].tzinfo is None:
        raise invalid("Informe data/hora com fuso horário.")
    if fields.get("timezone") and not valid_timezone(fields["timezone"]):
        raise invalid("Fuso horário inválido.")
    if "recurrence_rule" in fields:
        fields["recurrence_rule"] = recurrence.normalize(fields["recurrence_rule"])
    for k, v in fields.items():
        if v is None and k != "recurrence_rule":
            continue
        if k == "channels":
            v = list(dict.fromkeys(["in_app", *v]))
        setattr(r, k, v)
    if {"schedule_at", "recurrence_rule", "timezone"} & fields.keys() and r.status == "active":
        r.next_run_at = initial_next_run(r, utcnow())
        if r.next_run_at is None:
            r.status = "done"
    audit(db, ctx.workspace_id, ctx.actor, "reminder.updated", "reminder", r.id)
    db.commit()
    return ReminderOut.model_validate(r)


@router.delete("/reminders/{reminder_id}", status_code=204)
def delete_reminder(reminder_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> None:
    r = get_owned(db, Reminder, reminder_id, ctx.workspace_id, "Lembrete")
    db.delete(r)
    audit(db, ctx.workspace_id, ctx.actor, "reminder.deleted", "reminder", reminder_id)
    db.commit()


@router.post("/reminders/{reminder_id}/snooze", response_model=ReminderOut)
def snooze(reminder_id: uuid.UUID, body: SnoozeIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ReminderOut:
    r = get_owned(db, Reminder, reminder_id, ctx.workspace_id, "Lembrete")
    if r.status == "cancelled":
        raise AppError(409, "reminder_cancelled", "Lembrete cancelado.")
    until = utcnow() + timedelta(minutes=body.minutes)
    r.snoozed_until = until
    if not r.recurrence_rule and r.last_fired_at is None:
        r.next_run_at = None  # postpone the single pending occurrence
    if r.status == "done":
        r.status = "active"
    r.version += 1
    audit(db, ctx.workspace_id, ctx.actor, "reminder.snoozed", "reminder", r.id)
    db.commit()
    return ReminderOut.model_validate(r)


@router.post("/reminders/{reminder_id}/pause", response_model=ReminderOut)
def pause(reminder_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ReminderOut:
    r = get_owned(db, Reminder, reminder_id, ctx.workspace_id, "Lembrete")
    if r.status != "active":
        raise AppError(409, "invalid_state", "Somente lembretes ativos podem ser pausados.")
    r.status = "paused"
    r.version += 1
    audit(db, ctx.workspace_id, ctx.actor, "reminder.paused", "reminder", r.id)
    db.commit()
    return ReminderOut.model_validate(r)


@router.post("/reminders/{reminder_id}/resume", response_model=ReminderOut)
def resume(reminder_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ReminderOut:
    r = get_owned(db, Reminder, reminder_id, ctx.workspace_id, "Lembrete")
    if r.status != "paused":
        raise AppError(409, "invalid_state", "Somente lembretes pausados podem ser retomados.")
    r.status = "active"
    now = utcnow()
    if r.recurrence_rule:
        r.next_run_at = recurrence.next_after(r.schedule_at, r.recurrence_rule, r.timezone, now - timedelta(seconds=1))
    elif r.last_fired_at is None:
        r.next_run_at = r.schedule_at
    if r.next_run_at is None and r.snoozed_until is None:
        r.status = "done"
    r.version += 1
    audit(db, ctx.workspace_id, ctx.actor, "reminder.resumed", "reminder", r.id)
    db.commit()
    return ReminderOut.model_validate(r)
