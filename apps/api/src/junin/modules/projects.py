"""Simple projects linked to contacts, tasks and notes (R19)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from junin.api.deps import ctx_dep, db_dep
from junin.models import Contact, Note, Project, ProjectContact, Task
from junin.services.audit import audit
from junin.services.auth import Ctx
from junin.services.common import check_version, clean_tags, get_owned

router = APIRouter(tags=["projects"])
PStatus = Literal["active", "paused", "done", "archived"]


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(None, max_length=5000)
    status: PStatus = "active"
    tags: list[str] = Field(default_factory=list)
    contact_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)


class ProjectPatch(BaseModel):
    version: int
    name: str | None = Field(None, min_length=1, max_length=160)
    description: str | None = Field(None, max_length=5000)
    status: PStatus | None = None
    tags: list[str] | None = None
    contact_ids: list[uuid.UUID] | None = Field(None, max_length=100)


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    description: str | None
    status: str
    tags: list[str]
    version: int
    created_at: datetime
    updated_at: datetime
    contact_ids: list[uuid.UUID] = Field(default_factory=list)
    open_tasks: int = 0
    notes: int = 0


def _set_contacts(db: Session, ctx: Ctx, p: Project, contact_ids: list[uuid.UUID]) -> None:
    for cid in contact_ids:
        get_owned(db, Contact, cid, ctx.workspace_id, "Contato")
    db.execute(delete(ProjectContact).where(ProjectContact.project_id == p.id, ProjectContact.workspace_id == ctx.workspace_id))
    for cid in dict.fromkeys(contact_ids):
        db.add(ProjectContact(workspace_id=ctx.workspace_id, project_id=p.id, contact_id=cid))


def to_out(db: Session, p: Project) -> ProjectOut:
    out = ProjectOut.model_validate(p)
    out.contact_ids = list(db.scalars(select(ProjectContact.contact_id).where(ProjectContact.project_id == p.id, ProjectContact.workspace_id == p.workspace_id)))
    out.open_tasks = db.scalar(select(func.count()).where(Task.project_id == p.id, Task.workspace_id == p.workspace_id, Task.status.in_(["open", "in_progress"]))) or 0
    out.notes = db.scalar(select(func.count()).where(Note.project_id == p.id, Note.workspace_id == p.workspace_id, Note.deleted_at.is_(None))) or 0
    return out


@router.get("/projects", response_model=list[ProjectOut])
def get_projects(status: PStatus | None = None, contact_id: uuid.UUID | None = None, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> list[ProjectOut]:
    stmt = select(Project).where(Project.workspace_id == ctx.workspace_id)
    if status:
        stmt = stmt.where(Project.status == status)
    if contact_id:
        stmt = stmt.join(ProjectContact, (ProjectContact.project_id == Project.id) & (ProjectContact.workspace_id == Project.workspace_id)).where(ProjectContact.contact_id == contact_id)
    return [to_out(db, p) for p in db.scalars(stmt.order_by(Project.updated_at.desc()).limit(200))]


@router.post("/projects", response_model=ProjectOut, status_code=201)
def post_project(data: ProjectIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ProjectOut:
    p = Project(workspace_id=ctx.workspace_id, name=data.name.strip(), description=data.description, status=data.status, tags=clean_tags(data.tags))
    db.add(p)
    db.flush()
    _set_contacts(db, ctx, p, data.contact_ids)
    audit(db, ctx.workspace_id, ctx.actor, "project.created", "project", p.id)
    db.commit()
    return to_out(db, p)


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ProjectOut:
    return to_out(db, get_owned(db, Project, project_id, ctx.workspace_id, "Projeto"))


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def patch_project(project_id: uuid.UUID, patch: ProjectPatch, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ProjectOut:
    p = get_owned(db, Project, project_id, ctx.workspace_id, "Projeto")
    check_version(p, patch.version)
    fields = patch.model_dump(exclude_unset=True, exclude={"version", "contact_ids"})
    if "tags" in fields:
        fields["tags"] = clean_tags(fields["tags"])
    for k, v in fields.items():
        if v is None and k != "description":
            continue
        setattr(p, k, v)
    if patch.contact_ids is not None:
        _set_contacts(db, ctx, p, patch.contact_ids)
    audit(db, ctx.workspace_id, ctx.actor, "project.updated", "project", p.id)
    db.commit()
    return to_out(db, p)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> None:
    p = get_owned(db, Project, project_id, ctx.workspace_id, "Projeto")
    db.delete(p)
    audit(db, ctx.workspace_id, ctx.actor, "project.deleted", "project", project_id)
    db.commit()
