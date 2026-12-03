"""Global search (R11/R19).

Text search uses SQL ILIKE for user-authored content (tasks, notes, events,
contacts) and a bounded decrypt-and-match scan for encrypted message bodies
of currently allowed contacts. No plaintext message index exists, so message
search is limited to the most recent MESSAGE_SCAN_LIMIT messages (ADR-004).
Semantic search (pgvector) is P1-optional and disabled unless configured.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from junin.api.deps import ctx_dep, db_dep, limit
from junin.intelligence.text import normalize
from junin.models import CalendarEvent, Contact, Message, Note, Obligation, Task
from junin.security.crypto import decrypt
from junin.services.audit import audit
from junin.services.auth import Ctx

router = APIRouter(tags=["search"])
MESSAGE_SCAN_LIMIT = 3000
ALL_TYPES = ("tasks", "notes", "contacts", "events", "messages", "obligations")


class SearchHit(BaseModel):
    type: str
    id: uuid.UUID
    title: str
    snippet: str | None = None
    link: str
    contact_id: uuid.UUID | None = None
    occurred_at: str | None = None


class SearchOut(BaseModel):
    query: str
    items: list[SearchHit]
    semantic: bool
    message_scan_limit: int


def _snippet(text: str, q: str, width: int = 60) -> str:
    n = normalize(text)
    i = n.find(normalize(q))
    if i < 0:
        return text[: width * 2]
    start = max(0, i - width)
    return ("…" if start else "") + text[start : i + len(q) + width] + ("…" if i + len(q) + width < len(text) else "")


def search(db: Session, ctx: Ctx, q: str, types: set[str], contact_id: uuid.UUID | None = None, max_items: int = 50) -> list[SearchHit]:
    ws = ctx.workspace_id
    like = f"%{q}%"
    hits: list[SearchHit] = []
    if "tasks" in types:
        st = select(Task).where(Task.workspace_id == ws, or_(Task.title.ilike(like), Task.description.ilike(like)))
        if contact_id:
            st = st.where(Task.contact_id == contact_id)
        for t in db.scalars(st.order_by(Task.updated_at.desc()).limit(20)):
            hits.append(SearchHit(type="task", id=t.id, title=t.title, snippet=_snippet(t.description, q) if t.description else None, link=f"/tasks?task={t.id}", contact_id=t.contact_id))
    if "notes" in types:
        sn = select(Note).where(Note.workspace_id == ws, Note.deleted_at.is_(None), or_(Note.title.ilike(like), Note.body.ilike(like), Note.tags.contains([q.lower().lstrip("#")])))
        if contact_id:
            sn = sn.where(Note.contact_id == contact_id)
        for n in db.scalars(sn.order_by(Note.updated_at.desc()).limit(20)):
            hits.append(SearchHit(type="note", id=n.id, title=n.title, snippet=_snippet(n.body, q), link=f"/notes?note={n.id}", contact_id=n.contact_id))
    if "contacts" in types and not contact_id:
        for c in db.scalars(select(Contact).where(Contact.workspace_id == ws, or_(Contact.display_name.ilike(like), Contact.notes.ilike(like))).limit(20)):
            hits.append(SearchHit(type="contact", id=c.id, title=c.display_name, link=f"/contacts?contact={c.id}", contact_id=c.id))
    if "events" in types:
        se = select(CalendarEvent).where(CalendarEvent.workspace_id == ws, or_(CalendarEvent.title.ilike(like), CalendarEvent.description.ilike(like), CalendarEvent.location.ilike(like)))
        if contact_id:
            se = se.where(CalendarEvent.contact_id == contact_id)
        for e in db.scalars(se.limit(20)):
            hits.append(SearchHit(type="event", id=e.id, title=e.title, link=f"/calendar?event={e.id}", contact_id=e.contact_id))
    if "obligations" in types:
        so = select(Obligation).where(Obligation.workspace_id == ws, Obligation.topic.ilike(like))
        if contact_id:
            so = so.where(Obligation.contact_id == contact_id)
        for o in db.scalars(so.limit(20)):
            hits.append(SearchHit(type="obligation", id=o.id, title=o.topic, snippet=o.summary, link=f"/inbox?obligation={o.id}", contact_id=o.contact_id))
    if "messages" in types:
        hits.extend(search_messages(db, ctx, q, contact_id, 30))
    return hits[:max_items]


def search_messages(db: Session, ctx: Ctx, q: str, contact_id: uuid.UUID | None, max_hits: int, date_from: Any = None, date_to: Any = None) -> list[SearchHit]:
    ws = ctx.workspace_id
    allowed = select(Contact.id).where(Contact.workspace_id == ws, Contact.allowed.is_(True), Contact.blocked_at.is_(None))
    stmt = select(Message).where(Message.workspace_id == ws, Message.deleted_at.is_(None), Message.body_enc.is_not(None), Message.contact_id.in_(allowed))
    if contact_id:
        stmt = stmt.where(Message.contact_id == contact_id)
    if date_from is not None:
        stmt = stmt.where(Message.occurred_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(Message.occurred_at < date_to)
    needle = normalize(q)
    hits: list[SearchHit] = []
    for m in db.scalars(stmt.order_by(Message.occurred_at.desc()).limit(MESSAGE_SCAN_LIMIT)):
        body = decrypt(m.body_enc, f"{ws}:message") or ""
        if needle in normalize(body):
            hits.append(
                SearchHit(
                    type="message",
                    id=m.id,
                    title="Mensagem " + ("recebida" if m.direction == "incoming" else "enviada"),
                    snippet=_snippet(body, q),
                    link=f"/contacts?contact={m.contact_id}&message={m.id}",
                    contact_id=m.contact_id,
                    occurred_at=m.occurred_at.isoformat(),
                )
            )
            if len(hits) >= max_hits:
                break
    return hits


@router.get("/search", response_model=SearchOut, dependencies=[Depends(limit("search", 60))])
def get_search(
    q: str = Query(min_length=2, max_length=200),
    types: str | None = Query(None, description="tasks,notes,contacts,events,messages,obligations"),
    contact_id: uuid.UUID | None = None,
    db: Session = Depends(db_dep),
    ctx: Ctx = Depends(ctx_dep),
) -> SearchOut:
    wanted = set(types.split(",")) & set(ALL_TYPES) if types else set(ALL_TYPES)
    hits = search(db, ctx, q.strip(), wanted, contact_id)
    audit(db, ctx.workspace_id, ctx.actor, "search.performed", count=len(hits))
    db.commit()
    return SearchOut(query=q, items=hits, semantic=False, message_scan_limit=MESSAGE_SCAN_LIMIT)
