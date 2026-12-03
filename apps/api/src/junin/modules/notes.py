"""Notes with tags, links, revisions and trash (R07)."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from junin.api.deps import ctx_dep, db_dep
from junin.errors import AppError
from junin.models import Contact, Note, NoteRevision, Project, Task
from junin.services.audit import audit
from junin.services.auth import Ctx
from junin.services.common import check_version, clean_tags, get_owned, paginate
from junin.timeutil import utcnow

router = APIRouter(tags=["notes"])
MAX_REVISIONS = 20


class NoteIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    body: str = Field("", max_length=100_000)
    tags: list[str] = Field(default_factory=list)
    pinned: bool = False
    contact_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None


class NotePatch(BaseModel):
    version: int
    title: str | None = Field(None, min_length=1, max_length=300)
    body: str | None = Field(None, max_length=100_000)
    tags: list[str] | None = None
    pinned: bool | None = None
    contact_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    body: str
    tags: list[str]
    pinned: bool
    deleted_at: datetime | None
    contact_id: uuid.UUID | None
    project_id: uuid.UUID | None
    task_id: uuid.UUID | None
    version: int
    created_at: datetime
    updated_at: datetime


class RevisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    body: str
    note_version: int
    created_at: datetime


class NotePage(BaseModel):
    items: list[NoteOut]
    next_cursor: str | None


def _refs(db: Session, ctx: Ctx, contact_id: uuid.UUID | None, project_id: uuid.UUID | None, task_id: uuid.UUID | None) -> None:
    if contact_id:
        get_owned(db, Contact, contact_id, ctx.workspace_id, "Contato")
    if project_id:
        get_owned(db, Project, project_id, ctx.workspace_id, "Projeto")
    if task_id:
        get_owned(db, Task, task_id, ctx.workspace_id, "Tarefa")


def create_note(db: Session, ctx: Ctx, data: NoteIn, **extra: object) -> Note:
    _refs(db, ctx, data.contact_id, data.project_id, data.task_id)
    n = Note(
        workspace_id=ctx.workspace_id,
        title=data.title.strip(),
        body=data.body,
        tags=clean_tags(data.tags),
        pinned=data.pinned,
        contact_id=data.contact_id,
        project_id=data.project_id,
        task_id=data.task_id,
        **extra,
    )
    db.add(n)
    db.flush()
    audit(db, ctx.workspace_id, ctx.actor, "note.created", "note", n.id)
    return n


def update_note(db: Session, ctx: Ctx, note_id: uuid.UUID, patch: NotePatch) -> Note:
    n = get_owned(db, Note, note_id, ctx.workspace_id, "Nota")
    if n.deleted_at is not None:
        raise AppError(409, "in_trash", "Restaure a nota da lixeira antes de editar.")
    old_title, old_body, old_version = n.title, n.body, n.version
    check_version(n, patch.version)
    fields = patch.model_dump(exclude_unset=True, exclude={"version"})
    _refs(db, ctx, fields.get("contact_id"), fields.get("project_id"), fields.get("task_id"))
    if "tags" in fields:
        fields["tags"] = clean_tags(fields["tags"])
    for k, v in fields.items():
        if k in ("title", "body", "pinned", "tags") and v is None:
            continue
        setattr(n, k, v)
    if n.title != old_title or n.body != old_body:
        db.add(NoteRevision(workspace_id=ctx.workspace_id, note_id=n.id, title=old_title, body=old_body, note_version=old_version))
        db.flush()
        keep = select(NoteRevision.id).where(NoteRevision.note_id == n.id).order_by(NoteRevision.created_at.desc()).limit(MAX_REVISIONS)
        db.execute(delete(NoteRevision).where(NoteRevision.note_id == n.id, NoteRevision.id.not_in(keep)))
    audit(db, ctx.workspace_id, ctx.actor, "note.updated", "note", n.id)
    return n


def search_notes(
    db: Session, ctx: Ctx, q: str | None, tag: str | None, trash: bool, contact_id: uuid.UUID | None, project_id: uuid.UUID | None, cursor: str | None, limit: int | None
) -> tuple[list[Note], str | None]:
    stmt = select(Note).where(Note.workspace_id == ctx.workspace_id)
    stmt = stmt.where(Note.deleted_at.is_not(None) if trash else Note.deleted_at.is_(None))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Note.title.ilike(like), Note.body.ilike(like)))
    if tag:
        stmt = stmt.where(Note.tags.contains([tag.strip().lower().lstrip("#")]))
    if contact_id:
        stmt = stmt.where(Note.contact_id == contact_id)
    if project_id:
        stmt = stmt.where(Note.project_id == project_id)
    return paginate(db, stmt, Note.updated_at, Note.id, cursor, limit)


@router.get("/notes", response_model=NotePage)
def get_notes(
    q: str | None = Query(None, max_length=200),
    tag: str | None = None,
    trash: bool = False,
    contact_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    cursor: str | None = None,
    limit: int | None = None,
    db: Session = Depends(db_dep),
    ctx: Ctx = Depends(ctx_dep),
) -> NotePage:
    rows, nxt = search_notes(db, ctx, q, tag, trash, contact_id, project_id, cursor, limit)
    rows.sort(key=lambda n: not n.pinned) if not cursor else None
    return NotePage(items=[NoteOut.model_validate(n) for n in rows], next_cursor=nxt)


@router.get("/notes/tags", response_model=list[str])
def get_tags(db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> list[str]:
    rows = db.execute(select(func.unnest(Note.tags).label("t")).where(Note.workspace_id == ctx.workspace_id, Note.deleted_at.is_(None)).distinct()).all()
    return sorted(r[0] for r in rows)


@router.post("/notes", response_model=NoteOut, status_code=201)
def post_note(data: NoteIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> NoteOut:
    n = create_note(db, ctx, data)
    db.commit()
    return NoteOut.model_validate(n)


@router.get("/notes/{note_id}", response_model=NoteOut)
def get_note(note_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> NoteOut:
    return NoteOut.model_validate(get_owned(db, Note, note_id, ctx.workspace_id, "Nota"))


@router.get("/notes/{note_id}/revisions", response_model=list[RevisionOut])
def get_revisions(note_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> list[RevisionOut]:
    get_owned(db, Note, note_id, ctx.workspace_id, "Nota")
    rows = db.scalars(select(NoteRevision).where(NoteRevision.note_id == note_id, NoteRevision.workspace_id == ctx.workspace_id).order_by(NoteRevision.created_at.desc())).all()
    return [RevisionOut.model_validate(r) for r in rows]


@router.patch("/notes/{note_id}", response_model=NoteOut)
def patch_note(note_id: uuid.UUID, patch: NotePatch, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> NoteOut:
    n = update_note(db, ctx, note_id, patch)
    db.commit()
    return NoteOut.model_validate(n)


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: uuid.UUID, purge: bool = False, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> None:
    """First delete moves to trash; `purge=true` on a trashed note removes it permanently."""
    n = get_owned(db, Note, note_id, ctx.workspace_id, "Nota")
    if purge:
        if n.deleted_at is None:
            raise AppError(409, "not_in_trash", "Mova a nota para a lixeira antes de excluir definitivamente.")
        db.delete(n)
        audit(db, ctx.workspace_id, ctx.actor, "note.purged", "note", note_id)
    else:
        n.deleted_at = utcnow()
        n.version += 1
        audit(db, ctx.workspace_id, ctx.actor, "note.trashed", "note", note_id)
    db.commit()


@router.post("/notes/{note_id}/restore", response_model=NoteOut)
def restore_note(note_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> NoteOut:
    n = get_owned(db, Note, note_id, ctx.workspace_id, "Nota")
    n.deleted_at = None
    n.version += 1
    audit(db, ctx.workspace_id, ctx.actor, "note.restored", "note", note_id)
    db.commit()
    return NoteOut.model_validate(n)
