"""Periodic scheduler tick: windows, reminders, briefings, pre-meeting, follow-ups, retention.

Runs from the dispatcher loop and from Celery beat; a Postgres advisory lock
plus unique occurrence keys make concurrent or repeated ticks harmless.
"""

from __future__ import annotations

import contextlib
import logging
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from junin import recurrence
from junin.config import get_settings
from junin.intelligence import pipeline
from junin.models import (
    AuditEvent,
    IdempotencyKey,
    IngestNonce,
    JobRun,
    Media,
    Message,
    Reminder,
    ReminderOccurrence,
    ScheduledOccurrence,
    Workspace,
)
from junin.services.auth import Ctx
from junin.services.notifications import notify
from junin.services.preferences import get_prefs
from junin.timeutil import at_local, tz, utcnow

log = logging.getLogger("junin.scheduler")
LOCK_KEY = 4_204_242


def _once(db: Session, ws: uuid.UUID, kind: str, key: str) -> bool:
    row = db.execute(
        insert(ScheduledOccurrence)
        .values(id=uuid.uuid4(), workspace_id=ws, kind=kind, key=key, created_at=utcnow(), updated_at=utcnow())
        .on_conflict_do_nothing(index_elements=["workspace_id", "kind", "key"])
        .returning(ScheduledOccurrence.id)
    ).scalar()
    return row is not None


def fire_due_reminders(db: Session, now: datetime | None = None) -> int:
    now = now or utcnow()
    grace = timedelta(hours=get_settings().scheduler_grace_hours)
    fired = 0
    rows = db.scalars(select(Reminder).where(Reminder.status == "active", (Reminder.next_run_at <= now) | (Reminder.snoozed_until <= now)).with_for_update(skip_locked=True).limit(500)).all()
    for r in rows:
        if r.snoozed_until is not None and r.snoozed_until <= now:
            if _fire(db, r, r.snoozed_until, now, snooze=True):
                fired += 1
            r.snoozed_until = None
        if r.next_run_at is not None and r.next_run_at <= now:
            scheduled = r.next_run_at
            if r.recurrence_rule and now - scheduled > grace:
                # collapse a long outage into the most recent missed occurrence
                missed = recurrence.occurrences_between(r.schedule_at, r.recurrence_rule, r.timezone, scheduled, now + timedelta(seconds=1))
                scheduled = missed[-1] if missed else scheduled
            if _fire(db, r, scheduled, now, snooze=False):
                fired += 1
            r.next_run_at = recurrence.next_after(r.schedule_at, r.recurrence_rule, r.timezone, scheduled) if r.recurrence_rule else None
        if r.next_run_at is None and r.snoozed_until is None:
            r.status = "done"
    return fired


def _fire(db: Session, r: Reminder, scheduled: datetime, now: datetime, snooze: bool) -> bool:
    inserted = db.execute(
        insert(ReminderOccurrence)
        .values(
            id=uuid.uuid4(),
            workspace_id=r.workspace_id,
            reminder_id=r.id,
            scheduled_at=scheduled,
            fired_at=now,
            late=(now - scheduled) > timedelta(minutes=5),
            status="snoozed" if snooze else "fired",
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(index_elements=["reminder_id", "scheduled_at"])
        .returning(ReminderOccurrence.id)
    ).scalar()
    if inserted is None:
        return False
    r.last_fired_at = now
    late = (now - scheduled) > timedelta(minutes=5)
    local = scheduled.astimezone(tz(r.timezone)).strftime("%d/%m %H:%M")
    body = f"Agendado para {local}" + (" (atrasado após indisponibilidade)" if late else "")
    notify(
        db,
        r.workspace_id,
        f"reminder:{r.id}:{scheduled.isoformat()}",
        "reminder",
        f"Lembrete: {r.subject}",
        body,
        "high" if r.critical else "moderate",
        "reminder",
        r.id,
        f"/tasks?reminder={r.id}",
        channels=list(r.channels),
        critical=r.critical,
    )
    return True


def _ctx_for(db: Session, ws: Workspace) -> Ctx:
    prefs = get_prefs(db, ws.id)
    return Ctx(user_id=None, workspace_id=ws.id, timezone=prefs.timezone, actor="system:scheduler")


def briefings(db: Session, now: datetime | None = None) -> int:
    from junin.services import briefing

    now = now or utcnow()
    sent = 0
    for ws in db.scalars(select(Workspace)):
        prefs = get_prefs(db, ws.id)
        today = now.astimezone(tz(prefs.timezone)).date()
        for slot, hhmm in (("morning", prefs.briefing_morning), ("midday", prefs.briefing_midday), ("evening", prefs.briefing_evening)):
            if not hhmm:
                continue
            due = at_local(today, hhmm, prefs.timezone)
            if not (due <= now < due + timedelta(hours=2)):
                continue
            if not _once(db, ws.id, "briefing", f"{today.isoformat()}:{slot}"):
                continue
            data = briefing.build(db, _ctx_for(db, ws), today)
            title = {"morning": "Resumo da manhã", "midday": "Resumo do meio-dia", "evening": "Fechamento do dia"}[slot]
            notify(db, ws.id, f"briefing:{today.isoformat()}:{slot}", "briefing", title, data["headline"], "moderate", None, None, f"/?briefing={today.isoformat()}")
            sent += 1
    return sent


def premeeting(db: Session, now: datetime | None = None) -> int:
    from junin.modules.events import expand

    now = now or utcnow()
    sent = 0
    for ws in db.scalars(select(Workspace)):
        prefs = get_prefs(db, ws.id)
        if prefs.premeeting_minutes <= 0:
            continue
        ctx = _ctx_for(db, ws)
        for occ in expand(db, ctx, now, now + timedelta(minutes=prefs.premeeting_minutes)):
            if occ.all_day or occ.status != "confirmed" or occ.start_at is None or occ.start_at < now:
                continue
            if not _once(db, ws.id, "premeeting", occ.occurrence_key):
                continue
            local = occ.start_at.astimezone(tz(prefs.timezone)).strftime("%H:%M")
            notify(db, ws.id, f"premeeting:{occ.occurrence_key}", "premeeting", f"Em breve: {occ.title}", f"Começa às {local}.", "high", "event", occ.event_id, f"/calendar?event={occ.event_id}")
            sent += 1
    return sent


def retention(db: Session, now: datetime | None = None) -> dict[str, int]:
    s = get_settings()
    now = now or utcnow()
    out = {"messages": 0, "media_files": 0, "audit": 0}
    for ws in db.scalars(select(Workspace)):
        prefs = get_prefs(db, ws.id)
        cutoff = now - timedelta(days=prefs.retention_messages_days)
        for m in db.scalars(
            select(Media).join(Message, (Message.id == Media.message_id) & (Message.workspace_id == Media.workspace_id)).where(Message.workspace_id == ws.id, Message.occurred_at < cutoff)
        ):
            remove_media_file(m)
        res = db.execute(delete(Message).where(Message.workspace_id == ws.id, Message.occurred_at < cutoff))
        out["messages"] += int(res.rowcount or 0)  # type: ignore[attr-defined]
    for m in db.scalars(select(Media).where(Media.retention_at.is_not(None), Media.retention_at < now, Media.object_key.is_not(None))):
        remove_media_file(m)
        m.object_key = None
        out["media_files"] += 1
    res = db.execute(delete(AuditEvent).where(AuditEvent.created_at < now - timedelta(days=s.retention_audit_days)))
    out["audit"] = int(res.rowcount or 0)  # type: ignore[attr-defined]
    db.execute(delete(IngestNonce).where(IngestNonce.created_at < now - timedelta(days=1)))
    db.execute(delete(IdempotencyKey).where(IdempotencyKey.created_at < now - timedelta(days=7)))
    return out


def remove_media_file(m: Media) -> None:
    if not m.object_key:
        return
    path = Path(get_settings().media_dir) / m.object_key
    with contextlib.suppress(FileNotFoundError):
        os.remove(path)


def _record(db: Session, name: str, started: datetime, status: str, code: str | None = None) -> None:
    row = db.get(JobRun, name)
    if row is None:
        row = JobRun(name=name, runs=0)
        db.add(row)
    row.last_started_at = started
    row.last_finished_at = utcnow()
    row.last_status = status
    row.last_error_code = code
    row.runs = (row.runs or 0) + 1


def tick(db: Session, now: datetime | None = None) -> dict[str, int]:
    """One scheduler pass. Returns counters (empty if another instance holds the lock)."""
    started = utcnow()
    got = db.execute(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": LOCK_KEY}).scalar()
    if not got:
        db.rollback()
        return {}
    out: dict[str, int] = {}
    try:
        out["windows"] = pipeline.enqueue_due_windows(db)
        out["reminders"] = fire_due_reminders(db, now)
        out["briefings"] = briefings(db, now)
        out["premeeting"] = premeeting(db, now)
        out["followups"] = pipeline.touch_followups(db)
        hour_key = (now or utcnow()).astimezone(UTC).strftime("%Y-%m-%dT%H")
        first_ws = db.scalar(select(Workspace.id).limit(1))
        if first_ws is not None and _once(db, first_ws, "retention", hour_key):
            out.update({f"retention_{k}": v for k, v in retention(db, now).items()})
        _record(db, "scheduler", started, "ok")
        db.commit()
    except Exception as exc:
        db.rollback()
        _record(db, "scheduler", started, "error", type(exc).__name__[:60])
        db.commit()
        log.exception("scheduler_tick_failed")
        raise
    return out
