"""Automatic actions from monitored chats (ADR-010).

When the owner turns this on, a clear commitment *of the owner* with a due date and enough
confidence becomes a task plus a reminder without a click. Later messages that move the date
move both — unless the owner already edited them, which always wins.

Never sends anything on WhatsApp, never pays, never closes items by itself: a "resolved"
signal from the chat still goes to the inbox for the owner to confirm.
"""

from __future__ import annotations

import logging
from datetime import datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from junin.models import Contact, Obligation, Reminder, Task
from junin.services.audit import audit
from junin.services.auth import Ctx
from junin.services.runtime import effective
from junin.timeutil import tz, utcnow

log = logging.getLogger("junin.auto_actions")

ACTOR = "system:auto"
REMIND_BEFORE = timedelta(hours=1)
REMIND_AT_LOCAL = time(9, 0)
ELIGIBLE_STATUS = ("proposed", "open")


def reminder_time(o: Obligation, zone: str, now: datetime) -> datetime | None:
    """One hour before a timed deadline; 09:00 local on a date-only one. None if already past."""
    if o.due_at is not None:
        if o.due_at <= now:
            return None
        at = o.due_at - REMIND_BEFORE
        return at if at > now else now + timedelta(minutes=1)
    if o.due_date is not None:
        at = datetime.combine(o.due_date, REMIND_AT_LOCAL, tzinfo=tz(zone))
        if at > now:
            return at
        return now + timedelta(minutes=10) if o.due_date >= now.astimezone(tz(zone)).date() else None
    return None


def eligible(o: Obligation, min_confidence: float) -> bool:
    return o.actor == "owner" and o.kind != "meeting" and o.status in ELIGIBLE_STATUS and o.confidence >= min_confidence and (o.due_at is not None or o.due_date is not None)


def apply(db: Session, contact: Contact, o: Obligation, zone: str) -> str | None:
    """Create or keep in sync the task + reminder for ``o``. Returns what happened, for tests/metrics."""
    s = effective()
    if not s.auto_actions or not contact.allowed or contact.blocked_at is not None:
        return None
    if not eligible(o, s.auto_actions_min_confidence):
        return None
    from junin.modules.reminders import ReminderIn, create_reminder
    from junin.modules.tasks import TaskIn, compute_due_sort, create_task

    ctx = Ctx(user_id=None, workspace_id=o.workspace_id, timezone=zone, actor=ACTOR)
    now = utcnow()
    task = db.scalar(select(Task).where(Task.workspace_id == o.workspace_id, Task.obligation_id == o.id))
    if task is None:
        title = (o.topic or "Compromisso").strip()
        if contact.display_name and contact.display_name.lower() not in title.lower():
            title = f"{title} — {contact.display_name}"
        task = create_task(
            db,
            ctx,
            TaskIn(
                title=title[:300],
                description="Criada automaticamente a partir de uma conversa monitorada. Revise se precisar.",
                contact_id=contact.id,
                due_at=o.due_at,
                due_date=None if o.due_at else o.due_date,
                priority="high" if o.priority_score >= 70 else "normal",
            ),
            origin="inferred",
            obligation_id=o.id,
        )
        at = reminder_time(o, zone, now)
        if at is not None:
            create_reminder(db, ctx, ReminderIn(subject=task.title, schedule_at=at, task_id=task.id))
        audit(db, o.workspace_id, ACTOR, "auto_action.created", "task", task.id, obligation_id=str(o.id), reminder=at is not None)
        return "created"

    # Keep in sync only what the owner has not touched (version 1 = never edited).
    if task.status in ("done", "cancelled") or task.version != 1:
        return None
    new_due_at, new_due_date = o.due_at, None if o.due_at else o.due_date
    if (task.due_at, task.due_date) == (new_due_at, new_due_date):
        return None
    task.due_at, task.due_date = new_due_at, new_due_date
    task.due_sort = compute_due_sort(task)
    at = reminder_time(o, zone, now)
    rem = db.scalar(select(Reminder).where(Reminder.workspace_id == o.workspace_id, Reminder.task_id == task.id).order_by(Reminder.created_at).limit(1))
    if rem is not None and rem.version == 1 and rem.status == "active" and rem.recurrence_rule is None:
        if at is None:
            rem.status = "cancelled"
            rem.next_run_at = None
        else:
            rem.schedule_at = at
            rem.next_run_at = at
            rem.snoozed_until = None
    elif rem is None and at is not None:
        create_reminder(db, ctx, ReminderIn(subject=task.title, schedule_at=at, task_id=task.id))
    audit(db, o.workspace_id, ACTOR, "auto_action.updated", "task", task.id, obligation_id=str(o.id))
    return "updated"
