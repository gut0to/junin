"""Deterministic daily briefing built from the database (no LLM)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from junin.models import Alert, Contact, Obligation, Task
from junin.services.auth import Ctx
from junin.timeutil import tz, utcnow


def _task_ref(t: Task) -> dict[str, Any]:
    return {
        "id": str(t.id),
        "title": t.title,
        "due_at": t.due_at.isoformat() if t.due_at else None,
        "due_date": t.due_date.isoformat() if t.due_date else None,
        "priority": t.priority,
        "version": t.version,
    }


def build(db: Session, ctx: Ctx, day: date | None = None) -> dict[str, Any]:
    from junin.modules.events import expand

    zone = tz(ctx.timezone)
    now = utcnow()
    today = day or now.astimezone(zone).date()
    start = datetime.combine(today, time(), tzinfo=zone).astimezone(UTC)
    end = start + timedelta(days=1)
    ws = ctx.workspace_id
    active = Task.status.in_(["open", "in_progress"])
    overdue = db.scalars(select(Task).where(Task.workspace_id == ws, active, or_(Task.due_date < now.astimezone(zone).date(), Task.due_at < now)).order_by(Task.due_sort).limit(20)).all()
    due_today = db.scalars(select(Task).where(Task.workspace_id == ws, active, or_(Task.due_date == today, (Task.due_at >= start) & (Task.due_at < end))).order_by(Task.due_sort).limit(30)).all()
    overdue_ids = {t.id for t in overdue}
    due_today = [t for t in due_today if t.id not in overdue_ids]
    events = [o.model_dump(mode="json") for o in expand(db, ctx, start, end)]
    upcoming = [o.model_dump(mode="json") for o in expand(db, ctx, end, end + timedelta(days=3))][:10]
    alerts = db.scalars(select(Alert).where(Alert.workspace_id == ws, Alert.state.in_(["unread", "read"]), Alert.band.in_(["critical", "high"])).order_by(Alert.priority.desc()).limit(10)).all()
    since = now - timedelta(hours=24)
    promises = db.scalars(
        select(Obligation)
        .where(Obligation.workspace_id == ws, Obligation.actor == "owner", Obligation.speech_act == "promise", Obligation.status.in_(["proposed", "open"]), Obligation.created_at >= since)
        .limit(10)
    ).all()
    waiting = db.scalars(select(Obligation).where(Obligation.workspace_id == ws, Obligation.status == "waiting").order_by(Obligation.waiting_since).limit(10)).all()
    names: dict[uuid.UUID, str] = {}

    def cname(cid: uuid.UUID | None) -> str | None:
        if cid is None:
            return None
        if cid not in names:
            c = db.get(Contact, cid)
            names[cid] = c.display_name if c else "Contato"
        return names[cid]

    # The alert each obligation came from, so the dashboard row opens it.
    obl_ids = [o.id for o in [*promises, *waiting]]
    alert_of: dict[uuid.UUID, uuid.UUID] = {}
    if obl_ids:
        for oid, aid in db.execute(select(Alert.obligation_id, Alert.id).where(Alert.workspace_id == ws, Alert.obligation_id.in_(obl_ids)).order_by(Alert.created_at)):
            if oid is not None:
                alert_of[oid] = aid

    def obl(o: Obligation) -> dict[str, Any]:
        return {
            "id": str(o.id),
            "alert_id": str(alert_of[o.id]) if o.id in alert_of else None,
            "topic": o.topic,
            "kind": o.kind,
            "status": o.status,
            "contact": cname(o.contact_id),
            "due_date": o.due_date.isoformat() if o.due_date else None,
            "due_at": o.due_at.isoformat() if o.due_at else None,
        }

    sections = {
        "overdue_tasks": [_task_ref(t) for t in overdue],
        "today_tasks": [_task_ref(t) for t in due_today],
        "today_events": events,
        "upcoming_events": upcoming,
        "urgent_alerts": [{"id": str(a.id), "title": a.title, "band": a.band, "contact": cname(a.contact_id), "state": a.state} for a in alerts],
        "new_promises": [obl(o) for o in promises],
        "waiting_on_others": [obl(o) for o in waiting],
    }
    lines = []
    if sections["urgent_alerts"]:
        lines.append(f"{len(sections['urgent_alerts'])} alerta(s) importante(s)")
    if overdue:
        lines.append(f"{len(overdue)} tarefa(s) atrasada(s)")
    if due_today:
        lines.append(f"{len(due_today)} tarefa(s) para hoje")
    if events:
        lines.append(f"{len(events)} compromisso(s) hoje")
    if waiting:
        lines.append(f"{len(waiting)} aguardando retorno")
    return {
        "date": today.isoformat(),
        "timezone": ctx.timezone,
        "as_of": now.isoformat(),
        "headline": "; ".join(lines) if lines else "Nada urgente por enquanto.",
        **sections,
    }
