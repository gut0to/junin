"""Memory notes API (R11/R19, ADR-009): Obsidian-like notes the owner and the assistant write."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from junin.api.deps import Authed, ctx_dep, current, db_dep, limit
from junin.errors import AppError
from junin.models import Evidence, MemoryFact, MemoryLink
from junin.security.crypto import decrypt
from junin.services import memory as svc
from junin.services.audit import audit
from junin.services.auth import Ctx, require_recent_auth
from junin.services.common import check_version, get_owned
from junin.timeutil import utcnow

router = APIRouter(tags=["memory"])
Kind = Literal["fact", "decision", "preference", "lesson", "person", "commitment"]
Status = Literal["inferred", "confirmed", "rejected", "superseded"]
LinkType = Literal["supports", "contradicts", "depends_on", "related_to"]


class MemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    body: str = Field(validation_alias="fact")
    kind: Kind
    tags: list[str]
    status: Status
    origin: str
    contact_id: uuid.UUID | None
    project_id: uuid.UUID | None
    source_type: str
    source_id: uuid.UUID | None
    supersedes_id: uuid.UUID | None
    confidence: float
    observed_at: datetime
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime
    user_override: bool
    version: int


class LinkRef(BaseModel):
    id: uuid.UUID | None
    title: str | None
    status: str | None = None


class EdgeOut(BaseModel):
    id: uuid.UUID
    type: LinkType
    label: str
    rationale: str | None
    origin: str
    memory: LinkRef


class WikiLinkOut(BaseModel):
    title: str
    id: uuid.UUID | None


class MemoryEvidence(BaseModel):
    excerpt: str | None
    message_id: uuid.UUID | None
    note_id: uuid.UUID | None
    source_timestamp: datetime | None


class HistoryItem(BaseModel):
    id: uuid.UUID
    title: str
    status: Status
    updated_at: datetime


class MemoryDetail(BaseModel):
    memory: MemoryOut
    outgoing: list[EdgeOut]
    incoming: list[EdgeOut]
    wikilinks: list[WikiLinkOut]
    backlinks: list[LinkRef]
    history: list[HistoryItem]
    evidence: list[MemoryEvidence]


class MemoryIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=svc.MAX_BODY)
    kind: Kind = "fact"
    tags: list[str] = Field(default_factory=list, max_length=20)
    contact_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    supersedes_id: uuid.UUID | None = None


class MemoryPatch(BaseModel):
    version: int
    title: str | None = Field(None, min_length=1, max_length=200)
    body: str | None = Field(None, min_length=1, max_length=svc.MAX_BODY)
    kind: Kind | None = None
    tags: list[str] | None = Field(None, max_length=20)
    status: Literal["confirmed", "rejected", "inferred"] | None = None


class LinkIn(BaseModel):
    target_id: uuid.UUID
    type: LinkType = "related_to"
    rationale: str | None = Field(None, max_length=300)


class GraphOut(BaseModel):
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    truncated: bool


class MemoryCounts(BaseModel):
    confirmed: int
    inferred: int


def _out(m: MemoryFact) -> MemoryOut:
    return MemoryOut.model_validate(m)


@router.get("/memory", response_model=list[MemoryOut])
def list_memory(
    q: str | None = Query(None, max_length=200),
    status: Status | None = None,
    kind: Kind | None = None,
    tag: str | None = Query(None, max_length=60),
    contact_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    limit_: int = Query(100, alias="limit", ge=1, le=200),
    db: Session = Depends(db_dep),
    ctx: Ctx = Depends(ctx_dep),
) -> list[MemoryOut]:
    statuses: tuple[str, ...] = (status,) if status else ("confirmed", "inferred")
    rows = svc.recall(db, ctx.workspace_id, q, kind=kind, tag=tag, contact_id=contact_id, project_id=project_id, statuses=statuses, limit=limit_)
    return [_out(m) for m in rows]


@router.get("/memory/counts", response_model=MemoryCounts)
def memory_counts(db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> MemoryCounts:
    from sqlalchemy import func

    rows = dict(db.execute(select(MemoryFact.status, func.count()).where(MemoryFact.workspace_id == ctx.workspace_id).group_by(MemoryFact.status)).all())
    return MemoryCounts(confirmed=int(rows.get("confirmed", 0)), inferred=int(rows.get("inferred", 0)))


@router.get("/memory/graph", response_model=GraphOut)
def memory_graph(
    center: uuid.UUID | None = None,
    depth: int = Query(2, ge=1, le=3),
    include_hypotheses: bool = True,
    db: Session = Depends(db_dep),
    ctx: Ctx = Depends(ctx_dep),
) -> GraphOut:
    g = svc.graph(db, ctx.workspace_id, center, depth, include_hypotheses)
    return GraphOut(nodes=g.nodes, edges=g.edges, truncated=g.truncated)


@router.get("/memory/export", dependencies=[Depends(limit("export", 3, 3600))])
def memory_export(db: Session = Depends(db_dep), authed: Authed = Depends(current)) -> Response:
    """Obsidian vault (.zip). Personal data: requires recent re-authentication."""
    require_recent_auth(authed.session)
    data = svc.export_vault(db, authed.ctx.workspace_id)
    audit(db, authed.ctx.workspace_id, authed.ctx.actor, "memory.exported")
    db.commit()
    filename = f"junin-memorias-{utcnow().strftime('%Y%m%d-%H%M')}.zip"
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})


@router.get("/memory/{memory_id}", response_model=MemoryDetail)
def get_memory(memory_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> MemoryDetail:
    ws = ctx.workspace_id
    m = get_owned(db, MemoryFact, memory_id, ws, "Memória")
    links = svc.links_of(db, ws, m)
    ev = db.scalars(select(Evidence).where(Evidence.workspace_id == ws, Evidence.memory_fact_id == m.id).limit(10)).all()
    return MemoryDetail(
        memory=_out(m),
        outgoing=[EdgeOut.model_validate(e) for e in links["outgoing"]],
        incoming=[EdgeOut.model_validate(e) for e in links["incoming"]],
        wikilinks=[WikiLinkOut.model_validate(w) for w in links["wikilinks"]],
        backlinks=[LinkRef.model_validate(b) for b in links["backlinks"]],
        history=[HistoryItem.model_validate(h) for h in svc.history(db, ws, m)],
        evidence=[MemoryEvidence(excerpt=decrypt(e.excerpt_enc, f"{ws}:evidence"), message_id=e.message_id, note_id=e.note_id, source_timestamp=e.source_timestamp) for e in ev],
    )


@router.post("/memory", response_model=MemoryOut, status_code=201)
def post_memory(body: MemoryIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> MemoryOut:
    m, _ = svc.create(db, ctx, title=body.title, body=body.body, kind=body.kind, tags=body.tags, contact_id=body.contact_id, project_id=body.project_id, supersedes_id=body.supersedes_id)
    db.commit()
    return _out(m)


@router.patch("/memory/{memory_id}", response_model=MemoryOut)
def patch_memory(memory_id: uuid.UUID, body: MemoryPatch, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> MemoryOut:
    m = get_owned(db, MemoryFact, memory_id, ctx.workspace_id, "Memória")
    check_version(m, body.version)
    edited = False
    if body.title is not None:
        m.title = body.title.strip()
        edited = True
    if body.body is not None:
        m.fact = body.body.strip()
        edited = True
    if body.kind is not None:
        m.kind = body.kind
        edited = True
    if body.tags is not None:
        m.tags = svc.clean_tags(body.tags)
        edited = True
    if body.status is not None:
        svc.set_status(db, ctx, m, body.status)
    elif edited:
        m.user_override = True
        m.version += 1
        audit(db, ctx.workspace_id, ctx.actor, "memory.corrected", "memory", m.id)
    db.commit()
    return _out(m)


@router.delete("/memory/{memory_id}", status_code=204)
def delete_memory(memory_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> None:
    m = get_owned(db, MemoryFact, memory_id, ctx.workspace_id, "Memória")
    db.delete(m)
    audit(db, ctx.workspace_id, ctx.actor, "memory.deleted", "memory", memory_id)
    db.commit()


@router.post("/memory/{memory_id}/links", response_model=EdgeOut, status_code=201)
def post_link(memory_id: uuid.UUID, body: LinkIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> EdgeOut:
    m = get_owned(db, MemoryFact, memory_id, ctx.workspace_id, "Memória")
    e = svc.link(db, ctx, m, body.target_id, body.type, body.rationale)
    target = db.get(MemoryFact, e.target_id)
    db.commit()
    return EdgeOut(
        id=e.id,
        type=e.type,  # type: ignore[arg-type]
        label=svc.LINK_LABEL[e.type],
        rationale=e.rationale,
        origin=e.origin,
        memory=LinkRef(id=e.target_id, title=target.title if target else None, status=target.status if target else None),
    )


@router.delete("/memory/{memory_id}/links/{link_id}", status_code=204)
def delete_link(memory_id: uuid.UUID, link_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> None:
    e = get_owned(db, MemoryLink, link_id, ctx.workspace_id, "Relação")
    if memory_id not in (e.source_id, e.target_id):
        raise AppError(404, "not_found", "Relação não encontrada.")
    db.delete(e)
    audit(db, ctx.workspace_id, ctx.actor, "memory.unlinked", "memory", memory_id)
    db.commit()
