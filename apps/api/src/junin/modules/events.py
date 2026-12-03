"""Internal calendar: timed/all-day events, recurrence, conflicts (R08).

Series semantics: PATCH edits the whole series; a single occurrence can be
cancelled with ``POST /events/{id}/exclude`` (stored in ``exdates``). To change
one occurrence, exclude it and create a standalone event (documented in ADR-003).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from junin import recurrence
from junin.api.deps import ctx_dep, db_dep
from junin.errors import invalid
from junin.models import FAR_FUTURE, CalendarEvent, Contact, Project
from junin.services.audit import audit
from junin.services.auth import Ctx
from junin.services.common import check_version, get_owned
from junin.timeutil import tz, valid_timezone

router = APIRouter(tags=["calendar"])
EStatus = Literal["tentative", "confirmed", "cancelled"]


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(None, max_length=10_000)
    all_day: bool = False
    start_at: datetime | None = None
    end_at: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    timezone: str | None = None
    recurrence_rule: str | None = None
    location: str | None = Field(None, max_length=300)
    status: EStatus = "confirmed"
    contact_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None

    @field_validator("start_at", "end_at")
    @classmethod
    def _aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("informe data/hora com fuso horário")
        return v

    @model_validator(mode="after")
    def _range(self) -> EventIn:
        if self.all_day:
            if not (self.start_date and self.end_date):
                raise ValueError("evento de dia inteiro exige start_date e end_date (exclusivo)")
            if self.end_date <= self.start_date:
                raise ValueError("end_date deve ser posterior a start_date (fim exclusivo)")
            if self.start_at or self.end_at:
                raise ValueError("evento de dia inteiro não usa horário")
        else:
            if not (self.start_at and self.end_at):
                raise ValueError("evento com horário exige início e fim")
            if self.end_at <= self.start_at:
                raise ValueError("o fim deve ser depois do início")
            if self.start_date or self.end_date:
                raise ValueError("evento com horário não usa start_date/end_date")
        return self


class EventPatch(BaseModel):
    version: int
    title: str | None = Field(None, min_length=1, max_length=300)
    description: str | None = Field(None, max_length=10_000)
    all_day: bool | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    timezone: str | None = None
    recurrence_rule: str | None = None
    location: str | None = Field(None, max_length=300)
    status: EStatus | None = None
    contact_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    description: str | None
    all_day: bool
    start_at: datetime | None
    end_at: datetime | None
    start_date: date | None
    end_date: date | None
    timezone: str
    recurrence_rule: str | None
    exdates: list[str]
    location: str | None
    status: str
    contact_id: uuid.UUID | None
    project_id: uuid.UUID | None
    obligation_id: uuid.UUID | None
    version: int
    created_at: datetime
    updated_at: datetime


class Occurrence(BaseModel):
    event_id: uuid.UUID
    title: str
    all_day: bool
    start_at: datetime | None
    end_at: datetime | None
    start_date: date | None
    end_date: date | None
    timezone: str
    status: str
    location: str | None
    recurring: bool
    occurrence_key: str
    conflicts_with: list[str] = Field(default_factory=list)


def _start_sort(e: CalendarEvent) -> datetime:
    if e.start_at:
        return e.start_at
    if e.start_date:
        return datetime.combine(e.start_date, time(), tzinfo=tz(e.timezone)).astimezone(UTC)
    return FAR_FUTURE


def _validate(db: Session, ctx: Ctx, e: CalendarEvent) -> None:
    if not valid_timezone(e.timezone):
        raise invalid("Fuso horário inválido.")
    if e.all_day:
        if not (e.start_date and e.end_date and e.end_date > e.start_date):
            raise invalid("Datas do evento de dia inteiro inválidas (fim exclusivo).")
        e.start_at = e.end_at = None
    else:
        if not (e.start_at and e.end_at and e.end_at > e.start_at):
            raise invalid("O fim deve ser depois do início.")
        e.start_date = e.end_date = None
    e.recurrence_rule = recurrence.normalize(e.recurrence_rule)
    if e.contact_id:
        get_owned(db, Contact, e.contact_id, ctx.workspace_id, "Contato")
    if e.project_id:
        get_owned(db, Project, e.project_id, ctx.workspace_id, "Projeto")
    e.start_sort = _start_sort(e)


def create_event(db: Session, ctx: Ctx, data: EventIn, **extra: object) -> CalendarEvent:
    e = CalendarEvent(workspace_id=ctx.workspace_id, **data.model_dump(exclude={"timezone"}), timezone=data.timezone or ctx.timezone, **extra)
    _validate(db, ctx, e)
    db.add(e)
    db.flush()
    audit(db, ctx.workspace_id, ctx.actor, "event.created", "event", e.id)
    return e


def expand(db: Session, ctx: Ctx, start: datetime, end: datetime, include_cancelled: bool = False) -> list[Occurrence]:
    zone = ctx.timezone
    start_d = start.astimezone(tz(zone)).date()
    end_d = end.astimezone(tz(zone)).date() + timedelta(days=1)
    stmt = select(CalendarEvent).where(CalendarEvent.workspace_id == ctx.workspace_id)
    if not include_cancelled:
        stmt = stmt.where(CalendarEvent.status != "cancelled")
    stmt = stmt.where(or_(CalendarEvent.recurrence_rule.is_not(None), CalendarEvent.start_sort < end))
    occ: list[Occurrence] = []
    for e in db.scalars(stmt):
        ex = set(e.exdates or [])
        if e.all_day:
            assert e.start_date and e.end_date
            span = e.end_date - e.start_date
            for d in recurrence.date_occurrences_between(e.start_date, e.recurrence_rule, start_d - span, end_d):
                if d.isoformat() in ex or d + span <= start_d or d >= end_d:
                    continue
                occ.append(
                    Occurrence(
                        event_id=e.id,
                        title=e.title,
                        all_day=True,
                        start_at=None,
                        end_at=None,
                        start_date=d,
                        end_date=d + span,
                        timezone=e.timezone,
                        status=e.status,
                        location=e.location,
                        recurring=bool(e.recurrence_rule),
                        occurrence_key=f"{e.id}:{d.isoformat()}",
                    )
                )
        else:
            assert e.start_at and e.end_at
            dur = e.end_at - e.start_at
            for s in recurrence.occurrences_between(e.start_at, e.recurrence_rule, e.timezone, start - dur, end):
                if s.isoformat() in ex or s + dur <= start:
                    continue
                occ.append(
                    Occurrence(
                        event_id=e.id,
                        title=e.title,
                        all_day=False,
                        start_at=s,
                        end_at=s + dur,
                        start_date=None,
                        end_date=None,
                        timezone=e.timezone,
                        status=e.status,
                        location=e.location,
                        recurring=bool(e.recurrence_rule),
                        occurrence_key=f"{e.id}:{s.isoformat()}",
                    )
                )
    timed = sorted((o for o in occ if not o.all_day and o.status != "cancelled"), key=lambda o: o.start_at)  # type: ignore[arg-type,return-value]
    for i, a in enumerate(timed):
        for b in timed[i + 1 :]:
            assert a.end_at and b.start_at
            if b.start_at >= a.end_at:
                break
            a.conflicts_with.append(b.occurrence_key)
            b.conflicts_with.append(a.occurrence_key)

    def key(o: Occurrence) -> datetime:
        if o.start_at:
            return o.start_at
        assert o.start_date
        return datetime.combine(o.start_date, time(), tzinfo=tz(zone))

    return sorted(occ, key=key)


@router.get("/events", response_model=list[Occurrence])
def get_events(
    start: datetime = Query(alias="from"),
    end: datetime = Query(alias="to"),
    include_cancelled: bool = False,
    db: Session = Depends(db_dep),
    ctx: Ctx = Depends(ctx_dep),
) -> list[Occurrence]:
    if start.tzinfo is None or end.tzinfo is None:
        raise invalid("Informe o intervalo com fuso horário.")
    if end <= start or end - start > timedelta(days=62):
        raise invalid("Intervalo inválido (máximo 62 dias).")
    return expand(db, ctx, start, end, include_cancelled)


@router.post("/events", response_model=EventOut, status_code=201)
def post_event(data: EventIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> EventOut:
    e = create_event(db, ctx, data)
    db.commit()
    return EventOut.model_validate(e)


@router.get("/events/{event_id}", response_model=EventOut)
def get_event(event_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> EventOut:
    return EventOut.model_validate(get_owned(db, CalendarEvent, event_id, ctx.workspace_id, "Evento"))


@router.patch("/events/{event_id}", response_model=EventOut)
def patch_event(event_id: uuid.UUID, patch: EventPatch, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> EventOut:
    e = get_owned(db, CalendarEvent, event_id, ctx.workspace_id, "Evento")
    check_version(e, patch.version)
    for k, v in patch.model_dump(exclude_unset=True, exclude={"version"}).items():
        if v is None and k in ("title", "all_day", "timezone", "status"):
            continue
        if v is not None and k in ("start_at", "end_at") and v.tzinfo is None:
            raise invalid("Informe data/hora com fuso horário.")
        setattr(e, k, v)
    _validate(db, ctx, e)
    audit(db, ctx.workspace_id, ctx.actor, "event.updated", "event", e.id)
    db.commit()
    return EventOut.model_validate(e)


class ExcludeIn(BaseModel):
    version: int
    occurrence: str = Field(description="ISO do início da ocorrência (data para dia inteiro)")


@router.post("/events/{event_id}/exclude", response_model=EventOut)
def exclude_occurrence(event_id: uuid.UUID, body: ExcludeIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> EventOut:
    e = get_owned(db, CalendarEvent, event_id, ctx.workspace_id, "Evento")
    check_version(e, body.version)
    try:
        if e.all_day:
            key = date.fromisoformat(body.occurrence).isoformat()
        else:
            key = datetime.fromisoformat(body.occurrence).astimezone(UTC).isoformat()
    except ValueError as exc:
        raise invalid("Ocorrência inválida.") from exc
    e.exdates = sorted({*(e.exdates or []), key})
    audit(db, ctx.workspace_id, ctx.actor, "event.occurrence_cancelled", "event", e.id)
    db.commit()
    return EventOut.model_validate(e)


@router.delete("/events/{event_id}", status_code=204)
def delete_event(event_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> None:
    e = get_owned(db, CalendarEvent, event_id, ctx.workspace_id, "Evento")
    db.delete(e)
    audit(db, ctx.workspace_id, ctx.actor, "event.deleted", "event", event_id)
    db.commit()
