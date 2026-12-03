"""Task lists, tasks, checklists and recurring task completion (R06)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from junin import recurrence
from junin.api.deps import ctx_dep, db_dep
from junin.errors import AppError, invalid
from junin.models import FAR_FUTURE, ChecklistItem, Contact, Project, Task, TaskList
from junin.services.audit import audit
from junin.services.auth import Ctx
from junin.services.common import check_version, clean_tags, get_owned, paginate
from junin.timeutil import tz, utcnow, valid_timezone

router = APIRouter(tags=["tasks"])

Priority = Literal["low", "normal", "high", "urgent"]
Status = Literal["open", "in_progress", "done", "cancelled"]


# ---------------------------------------------------------------- schemas


class ListIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    color: str | None = Field(None, max_length=20)
    icon: str | None = Field(None, max_length=40)
    sort_order: int = 0


class ListPatch(BaseModel):
    version: int
    name: str | None = Field(None, min_length=1, max_length=120)
    color: str | None = Field(None, max_length=20)
    icon: str | None = Field(None, max_length=40)
    sort_order: int | None = None


class ListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    color: str | None
    icon: str | None
    sort_order: int
    version: int
    open_count: int = 0


class ChecklistIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    done: bool = False


class ChecklistOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    text: str
    done: bool
    position: int


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(None, max_length=10_000)
    list_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    priority: Priority = "normal"
    status: Status = "open"
    due_at: datetime | None = None
    due_date: date | None = None
    timezone: str | None = None
    recurrence_rule: str | None = None
    tags: list[str] = Field(default_factory=list)
    checklist: list[ChecklistIn] = Field(default_factory=list, max_length=100)

    @field_validator("due_at")
    @classmethod
    def _aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("informe data/hora com fuso horário")
        return v

    @model_validator(mode="after")
    def _one_due(self) -> TaskIn:
        if self.due_at and self.due_date:
            raise ValueError("informe prazo com hora (due_at) ou só a data (due_date), não ambos")
        if self.recurrence_rule and not (self.due_at or self.due_date):
            raise ValueError("tarefa recorrente precisa de prazo inicial")
        return self


class TaskPatch(BaseModel):
    version: int
    title: str | None = Field(None, min_length=1, max_length=300)
    description: str | None = Field(None, max_length=10_000)
    list_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    priority: Priority | None = None
    status: Literal["open", "in_progress", "cancelled"] | None = None
    due_at: datetime | None = None
    due_date: date | None = None
    timezone: str | None = None
    recurrence_rule: str | None = None
    tags: list[str] | None = None
    checklist: list[ChecklistIn] | None = Field(None, max_length=100)

    @field_validator("due_at")
    @classmethod
    def _aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("informe data/hora com fuso horário")
        return v


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    description: str | None
    list_id: uuid.UUID | None
    contact_id: uuid.UUID | None
    project_id: uuid.UUID | None
    obligation_id: uuid.UUID | None
    origin: str
    priority: str
    status: str
    due_at: datetime | None
    due_date: date | None
    timezone: str
    recurrence_rule: str | None
    completed_at: datetime | None
    tags: list[str]
    version: int
    created_at: datetime
    updated_at: datetime
    checklist: list[ChecklistOut] = Field(default_factory=list)
    overdue: bool = False


class Page(BaseModel):
    items: list[TaskOut]
    next_cursor: str | None


class VersionIn(BaseModel):
    version: int


# ---------------------------------------------------------------- helpers


def compute_due_sort(t: Task) -> datetime:
    if t.due_at is not None:
        return t.due_at
    if t.due_date is not None:
        # End of the local day: date-only deadlines are never treated as 00:00.
        end = datetime.combine(t.due_date, time(23, 59, 59), tzinfo=tz(t.timezone))
        return end.astimezone(UTC)
    return FAR_FUTURE


def is_overdue(t: Task, now: datetime) -> bool:
    if t.status in ("done", "cancelled"):
        return False
    if t.due_at is not None:
        return t.due_at < now
    if t.due_date is not None:
        return t.due_date < now.astimezone(tz(t.timezone)).date()
    return False


def _validate_refs(db: Session, ctx: Ctx, list_id: uuid.UUID | None, contact_id: uuid.UUID | None, project_id: uuid.UUID | None) -> None:
    if list_id:
        get_owned(db, TaskList, list_id, ctx.workspace_id, "Lista")
    if contact_id:
        get_owned(db, Contact, contact_id, ctx.workspace_id, "Contato")
    if project_id:
        get_owned(db, Project, project_id, ctx.workspace_id, "Projeto")


def to_out(db: Session, t: Task, now: datetime | None = None) -> TaskOut:
    items = db.scalars(select(ChecklistItem).where(ChecklistItem.task_id == t.id, ChecklistItem.workspace_id == t.workspace_id).order_by(ChecklistItem.position)).all()
    out = TaskOut.model_validate(t)
    out.checklist = [ChecklistOut.model_validate(i) for i in items]
    out.overdue = is_overdue(t, now or utcnow())
    return out


def _set_checklist(db: Session, t: Task, items: list[ChecklistIn]) -> None:
    db.execute(delete(ChecklistItem).where(ChecklistItem.task_id == t.id, ChecklistItem.workspace_id == t.workspace_id))
    for pos, item in enumerate(items):
        db.add(ChecklistItem(workspace_id=t.workspace_id, task_id=t.id, text=item.text, done=item.done, position=pos))


# ---------------------------------------------------------------- services


def create_task(db: Session, ctx: Ctx, data: TaskIn, origin: str = "manual", **extra: object) -> Task:
    _validate_refs(db, ctx, data.list_id, data.contact_id, data.project_id)
    zone = data.timezone or ctx.timezone
    if not valid_timezone(zone):
        raise invalid("Fuso horário inválido.")
    t = Task(
        workspace_id=ctx.workspace_id,
        title=data.title.strip(),
        description=data.description,
        list_id=data.list_id,
        contact_id=data.contact_id,
        project_id=data.project_id,
        priority=data.priority,
        status=data.status,
        due_at=data.due_at,
        due_date=data.due_date,
        timezone=zone,
        recurrence_rule=recurrence.normalize(data.recurrence_rule),
        tags=clean_tags(data.tags),
        origin=origin,
        **extra,
    )
    if data.status == "done":
        t.completed_at = utcnow()
    t.due_sort = compute_due_sort(t)
    db.add(t)
    db.flush()
    _set_checklist(db, t, data.checklist)
    audit(db, ctx.workspace_id, ctx.actor, "task.created", "task", t.id, source=origin)
    return t


def update_task(db: Session, ctx: Ctx, task_id: uuid.UUID, patch: TaskPatch) -> Task:
    t = get_owned(db, Task, task_id, ctx.workspace_id, "Tarefa")
    check_version(t, patch.version)
    fields = patch.model_dump(exclude_unset=True, exclude={"version", "checklist"})
    _validate_refs(db, ctx, fields.get("list_id"), fields.get("contact_id"), fields.get("project_id"))
    if "due_at" in fields and fields["due_at"] is not None:
        t.due_date = None
    if "due_date" in fields and fields["due_date"] is not None:
        t.due_at = None
    if "recurrence_rule" in fields:
        fields["recurrence_rule"] = recurrence.normalize(fields["recurrence_rule"])
    if "tags" in fields:
        fields["tags"] = clean_tags(fields["tags"])
    if "timezone" in fields and fields["timezone"] is not None and not valid_timezone(fields["timezone"]):
        raise invalid("Fuso horário inválido.")
    if "title" in fields and fields["title"] is None:
        fields.pop("title")
    for k, v in fields.items():
        if k == "timezone" and v is None:
            continue
        setattr(t, k, v)
    if t.recurrence_rule and not (t.due_at or t.due_date):
        raise invalid("Tarefa recorrente precisa de prazo.")
    if t.status != "done":
        t.completed_at = None
    t.due_sort = compute_due_sort(t)
    if patch.checklist is not None:
        _set_checklist(db, t, patch.checklist)
    audit(db, ctx.workspace_id, ctx.actor, "task.updated", "task", t.id)
    return t


def _next_occurrence(t: Task) -> tuple[datetime | None, date | None]:
    assert t.recurrence_rule
    if t.due_at is not None:
        return recurrence.next_after(t.due_at, t.recurrence_rule, t.timezone, t.due_at), None
    assert t.due_date is not None
    return None, recurrence.next_date_after(t.due_date, t.recurrence_rule, t.due_date)


def complete_task(db: Session, ctx: Ctx, task_id: uuid.UUID, version: int) -> tuple[Task, Task | None]:
    t = get_owned(db, Task, task_id, ctx.workspace_id, "Tarefa")
    if t.status == "done":
        return t, None
    check_version(t, version)
    t.status = "done"
    t.completed_at = utcnow()
    nxt: Task | None = None
    if t.recurrence_rule:
        next_at, next_date = _next_occurrence(t)
        if next_at or next_date:
            root = t.recurrence_parent_id or t.id
            key = f"{root}:{(next_at or next_date).isoformat()}"  # type: ignore[union-attr]
            existing = db.scalar(select(Task).where(Task.workspace_id == ctx.workspace_id, Task.occurrence_key == key))
            if existing is None:
                nxt = Task(
                    workspace_id=ctx.workspace_id,
                    title=t.title,
                    description=t.description,
                    list_id=t.list_id,
                    contact_id=t.contact_id,
                    project_id=t.project_id,
                    priority=t.priority,
                    status="open",
                    due_at=next_at,
                    due_date=next_date,
                    timezone=t.timezone,
                    recurrence_rule=t.recurrence_rule,
                    recurrence_parent_id=root,
                    occurrence_key=key,
                    tags=list(t.tags),
                    origin="recurrence",
                )
                nxt.due_sort = compute_due_sort(nxt)
                try:
                    with db.begin_nested():
                        db.add(nxt)
                        db.flush()
                except IntegrityError:
                    nxt = None
                else:
                    items = db.scalars(select(ChecklistItem).where(ChecklistItem.task_id == t.id, ChecklistItem.workspace_id == t.workspace_id).order_by(ChecklistItem.position)).all()
                    for i in items:
                        db.add(ChecklistItem(workspace_id=t.workspace_id, task_id=nxt.id, text=i.text, done=False, position=i.position))
            else:
                nxt = existing
    audit(db, ctx.workspace_id, ctx.actor, "task.completed", "task", t.id)
    return t, nxt


def reopen_task(db: Session, ctx: Ctx, task_id: uuid.UUID, version: int) -> Task:
    t = get_owned(db, Task, task_id, ctx.workspace_id, "Tarefa")
    check_version(t, version)
    t.status = "open"
    t.completed_at = None
    audit(db, ctx.workspace_id, ctx.actor, "task.reopened", "task", t.id)
    return t


def list_tasks(
    db: Session,
    ctx: Ctx,
    view: str = "all",
    list_id: uuid.UUID | None = None,
    contact_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    q: str | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> tuple[list[Task], str | None]:
    stmt = select(Task).where(Task.workspace_id == ctx.workspace_id)
    now = utcnow()
    today = now.astimezone(tz(ctx.timezone)).date()
    day_end = datetime.combine(today + timedelta(days=1), time(), tzinfo=tz(ctx.timezone)).astimezone(UTC)
    active = Task.status.in_(["open", "in_progress"])
    desc = False
    sort = Task.due_sort
    if view == "today":
        stmt = stmt.where(active, or_(Task.due_date <= today, Task.due_at < day_end))
    elif view == "overdue":
        stmt = stmt.where(active, or_(Task.due_date < today, Task.due_at < now))
    elif view == "upcoming":
        stmt = stmt.where(active, or_(Task.due_date > today, Task.due_at >= day_end))
    elif view == "nodate":
        stmt = stmt.where(active, Task.due_at.is_(None), Task.due_date.is_(None))
    elif view == "done":
        stmt = stmt.where(Task.status == "done")
        sort, desc = Task.updated_at, True
    elif view == "open":
        stmt = stmt.where(active)
    elif view != "all":
        raise invalid("Visão de tarefas inválida.")
    if list_id:
        stmt = stmt.where(Task.list_id == list_id)
    if contact_id:
        stmt = stmt.where(Task.contact_id == contact_id)
    if project_id:
        stmt = stmt.where(Task.project_id == project_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Task.title.ilike(like), Task.description.ilike(like), Task.tags.contains([q.strip().lower()])))
    return paginate(db, stmt, sort, Task.id, cursor, limit, desc=desc)


# ---------------------------------------------------------------- routes: lists


@router.get("/lists", response_model=list[ListOut])
def get_lists(db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> list[ListOut]:
    lists = db.scalars(select(TaskList).where(TaskList.workspace_id == ctx.workspace_id).order_by(TaskList.sort_order, TaskList.name)).all()
    counts = dict(db.execute(select(Task.list_id, func.count()).where(Task.workspace_id == ctx.workspace_id, Task.status.in_(["open", "in_progress"])).group_by(Task.list_id)).all())
    out = []
    for lst in lists:
        o = ListOut.model_validate(lst)
        o.open_count = int(counts.get(lst.id, 0))
        out.append(o)
    return out


@router.post("/lists", response_model=ListOut, status_code=201)
def post_list(data: ListIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ListOut:
    lst = TaskList(workspace_id=ctx.workspace_id, **data.model_dump())
    db.add(lst)
    db.flush()
    audit(db, ctx.workspace_id, ctx.actor, "list.created", "task_list", lst.id)
    db.commit()
    return ListOut.model_validate(lst)


@router.get("/lists/{list_id}", response_model=ListOut)
def get_list(list_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ListOut:
    return ListOut.model_validate(get_owned(db, TaskList, list_id, ctx.workspace_id, "Lista"))


@router.patch("/lists/{list_id}", response_model=ListOut)
def patch_list(list_id: uuid.UUID, patch: ListPatch, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> ListOut:
    lst = get_owned(db, TaskList, list_id, ctx.workspace_id, "Lista")
    check_version(lst, patch.version)
    for k, v in patch.model_dump(exclude_unset=True, exclude={"version"}).items():
        if v is not None or k in ("color", "icon"):
            setattr(lst, k, v)
    db.commit()
    return ListOut.model_validate(lst)


@router.delete("/lists/{list_id}", status_code=204)
def delete_list(list_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> None:
    lst = get_owned(db, TaskList, list_id, ctx.workspace_id, "Lista")
    db.delete(lst)  # tasks keep existing without list (FK SET NULL)
    audit(db, ctx.workspace_id, ctx.actor, "list.deleted", "task_list", list_id)
    db.commit()


# ---------------------------------------------------------------- routes: tasks


@router.get("/tasks", response_model=Page)
def get_tasks(
    view: str = "open",
    list_id: uuid.UUID | None = None,
    contact_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    q: str | None = Query(None, max_length=200),
    cursor: str | None = None,
    limit: int | None = None,
    db: Session = Depends(db_dep),
    ctx: Ctx = Depends(ctx_dep),
) -> Page:
    rows, nxt = list_tasks(db, ctx, view, list_id, contact_id, project_id, q, cursor, limit)
    now = utcnow()
    return Page(items=[to_out(db, t, now) for t in rows], next_cursor=nxt)


@router.post("/tasks", response_model=TaskOut, status_code=201)
def post_task(data: TaskIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> TaskOut:
    t = create_task(db, ctx, data)
    db.commit()
    return to_out(db, t)


@router.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(task_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> TaskOut:
    return to_out(db, get_owned(db, Task, task_id, ctx.workspace_id, "Tarefa"))


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def patch_task(task_id: uuid.UUID, patch: TaskPatch, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> TaskOut:
    t = update_task(db, ctx, task_id, patch)
    db.commit()
    return to_out(db, t)


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> None:
    t = get_owned(db, Task, task_id, ctx.workspace_id, "Tarefa")
    db.delete(t)
    audit(db, ctx.workspace_id, ctx.actor, "task.deleted", "task", task_id)
    db.commit()


class CompleteOut(BaseModel):
    task: TaskOut
    next_occurrence: TaskOut | None


@router.post("/tasks/{task_id}/complete", response_model=CompleteOut)
def post_complete(task_id: uuid.UUID, body: VersionIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> CompleteOut:
    t, nxt = complete_task(db, ctx, task_id, body.version)
    db.commit()
    return CompleteOut(task=to_out(db, t), next_occurrence=to_out(db, nxt) if nxt else None)


@router.post("/tasks/{task_id}/reopen", response_model=TaskOut)
def post_reopen(task_id: uuid.UUID, body: VersionIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> TaskOut:
    t = reopen_task(db, ctx, task_id, body.version)
    db.commit()
    return to_out(db, t)


class ChecklistToggle(BaseModel):
    done: bool


@router.post("/tasks/{task_id}/checklist/{item_id}", response_model=TaskOut)
def toggle_item(task_id: uuid.UUID, item_id: uuid.UUID, body: ChecklistToggle, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> TaskOut:
    t = get_owned(db, Task, task_id, ctx.workspace_id, "Tarefa")
    item = get_owned(db, ChecklistItem, item_id, ctx.workspace_id, "Item")
    if item.task_id != t.id:
        raise AppError(404, "not_found", "Item não encontrado.")
    item.done = body.done
    t.version += 1
    db.commit()
    return to_out(db, t)
