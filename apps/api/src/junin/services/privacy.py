"""Data subject operations: export, contact purge, account purge and tombstones (R15).

Purges are physical deletes cascading to messages, media, evidence,
obligations, alerts, memory and analyses. A tombstone (identifiers only,
no content) is appended outside the database so a restore of an older
backup re-applies deletions before serving (see scripts/restore).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from junin.config import get_settings
from junin.models import (
    CalendarEvent,
    ChatMessage,
    ChatSession,
    Contact,
    Media,
    Message,
    Note,
    Obligation,
    Project,
    Reminder,
    Task,
    TaskList,
    Workspace,
)
from junin.security.crypto import decrypt
from junin.services.audit import audit
from junin.services.auth import Ctx
from junin.timeutil import utcnow
from junin.worker.scheduler import remove_media_file


def write_tombstone(record: dict[str, Any]) -> None:
    path = Path(get_settings().tombstone_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({**record, "at": utcnow().isoformat()}) + "\n")


def purge_contact(db: Session, ctx: Ctx, contact: Contact) -> dict[str, int]:
    ws = ctx.workspace_id
    counts = {
        "messages": len(db.scalars(select(Message.id).where(Message.workspace_id == ws, Message.contact_id == contact.id)).all()),
        "obligations": len(db.scalars(select(Obligation.id).where(Obligation.workspace_id == ws, Obligation.contact_id == contact.id)).all()),
    }
    for m in db.scalars(
        select(Media).join(Message, (Message.id == Media.message_id) & (Message.workspace_id == Media.workspace_id)).where(Message.contact_id == contact.id, Message.workspace_id == ws)
    ):
        remove_media_file(m)
    write_tombstone({"kind": "contact", "workspace_id": str(ws), "contact_id": str(contact.id), "external_ref_hash": contact.external_ref_hash})
    db.delete(contact)  # FK cascades: messages, media, evidence, obligations, alerts, memory, windows, analyses
    audit(db, ws, ctx.actor, "privacy.contact_purged", "contact", contact.id, count=counts["messages"])
    return counts


def purge_workspace_content(db: Session, ctx: Ctx) -> None:
    """Delete all personal content of the workspace, keeping only the owner login."""
    ws = ctx.workspace_id
    for m in db.scalars(select(Media).where(Media.workspace_id == ws)):
        remove_media_file(m)
    write_tombstone({"kind": "workspace_content", "workspace_id": str(ws)})
    for model in (Contact, Task, TaskList, Note, Project, CalendarEvent, Reminder, ChatSession):
        db.execute(delete(model).where(model.workspace_id == ws))  # type: ignore[attr-defined]
    audit(db, ws, ctx.actor, "privacy.workspace_purged")


def _rows(db: Session, model: Any, ws: uuid.UUID, exclude: set[str] | None = None) -> list[dict[str, Any]]:
    out = []
    for obj in db.scalars(select(model).where(model.workspace_id == ws)):
        row = {}
        for col in obj.__table__.columns:
            if exclude and col.name in exclude:
                continue
            v = getattr(obj, col.name)
            row[col.name] = v.isoformat() if isinstance(v, datetime) else (str(v) if isinstance(v, uuid.UUID) else (v.isoformat() if hasattr(v, "isoformat") else v))
        out.append(row)
    return out


def export_workspace(db: Session, ctx: Ctx) -> dict[str, Any]:
    ws = ctx.workspace_id
    w = db.get(Workspace, ws)
    messages = []
    for m in db.scalars(select(Message).where(Message.workspace_id == ws).order_by(Message.occurred_at)):
        messages.append(
            {
                "id": str(m.id),
                "contact_id": str(m.contact_id),
                "direction": m.direction,
                "occurred_at": m.occurred_at.isoformat(),
                "kind": m.kind,
                "source": m.source,
                "body": decrypt(m.body_enc, f"{ws}:message") if m.body_enc else None,
            }
        )
    chat = []
    for cm in db.scalars(select(ChatMessage).where(ChatMessage.workspace_id == ws).order_by(ChatMessage.created_at)):
        chat.append({"session_id": str(cm.session_id), "role": cm.role, "content": decrypt(cm.content_enc, f"{ws}:chat"), "created_at": cm.created_at.isoformat()})
    from junin.models import Alert, MemoryFact, Preferences

    prefs = db.get(Preferences, ws)
    audit(db, ws, ctx.actor, "privacy.exported", count=len(messages))
    return {
        "format": "junin-export-v1",
        "exported_at": utcnow().isoformat(),
        "workspace": {"id": str(ws), "name": w.name if w else None, "timezone": w.timezone if w else None},
        "preferences": prefs.data if prefs else {},
        "contacts": _rows(db, Contact, ws, {"external_ref_enc", "external_ref_hash"}),
        "projects": _rows(db, Project, ws),
        "task_lists": _rows(db, TaskList, ws),
        "tasks": _rows(db, Task, ws),
        "notes": _rows(db, Note, ws),
        "events": _rows(db, CalendarEvent, ws),
        "reminders": _rows(db, Reminder, ws),
        "obligations": _rows(db, Obligation, ws),
        "alerts": _rows(db, Alert, ws),
        "memory": _rows(db, MemoryFact, ws),
        "messages": messages,
        "chat": chat,
    }
