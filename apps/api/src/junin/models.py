"""Relational model.

Every business entity carries ``workspace_id``. Relationships between
workspace-scoped entities use composite foreign keys ``(workspace_id, x_id)``
referencing ``(workspace_id, id)`` so the database itself refuses links
across workspaces. Timestamps are ``timestamptz`` stored in UTC; due dates
without a time use ``DATE``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

from junin.timeutil import utcnow

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
    type_annotation_map = {
        dict[str, Any]: JSONB,
        list[str]: ARRAY(Text),
    }

    def __init__(self, **kwargs: Any) -> None:
        """Apply Python-side column defaults at construction time.

        SQLAlchemy only fills ``default=`` on INSERT; code that reads or
        increments a fresh object before flush (counters, versions, ids)
        would otherwise see ``None``.
        """
        for prop in sa_inspect(type(self)).column_attrs:
            if prop.key in kwargs or len(prop.columns) != 1:
                continue
            default = prop.columns[0].default
            if default is None:
                continue
            if default.is_scalar:
                kwargs[prop.key] = default.arg  # type: ignore[attr-defined]
            elif default.is_callable:
                kwargs[prop.key] = default.arg(None)  # type: ignore[attr-defined]
        cls = type(self)
        for key, value in kwargs.items():
            if not hasattr(cls, key):
                raise TypeError(f"{key!r} is an invalid keyword argument for {cls.__name__}")
            setattr(self, key, value)


FAR_FUTURE = datetime(9999, 12, 31, tzinfo=UTC)


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Timestamps:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class WsEntity(Timestamps):
    """Workspace-scoped entity with UUID primary key."""

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)

    @declared_attr
    def workspace_id(cls) -> Mapped[uuid.UUID]:
        return mapped_column(UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)


def ws_fk(cols: list[str], table: str, ondelete: str | None = None) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["workspace_id", *cols],
        [f"{table}.workspace_id", f"{table}.id"],
        ondelete=ondelete,
    )


def set_null(col: str) -> str:
    return f"SET NULL ({col})"


def ws_unique(table: str) -> UniqueConstraint:
    return UniqueConstraint("workspace_id", "id", name=f"uq_{table}_ws_id")


# ---------------------------------------------------------------- identity


class Workspace(Base, Timestamps):
    __tablename__ = "workspaces"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120))
    timezone: Mapped[str] = mapped_column(String(64), default="America/Sao_Paulo")


class User(Base, Timestamps):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(String(120))
    timezone: Mapped[str] = mapped_column(String(64), default="America/Sao_Paulo")
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Membership(Base, Timestamps):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(20), default="owner")


class AuthSession(Base):
    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reauth_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Preferences(Base, Timestamps):
    __tablename__ = "preferences"
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)


class AppSetting(Base, Timestamps):
    """Server-wide settings edited from the UI (ADR-010). A single row (id=1) overrides `.env` defaults.

    ``data`` holds plain values; ``secrets`` holds AES-GCM ciphertexts (never returned by the API).
    """

    __tablename__ = "app_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    secrets: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (CheckConstraint("id = 1", name="singleton"),)


class ApiToken(Base, WsEntity):
    __tablename__ = "api_tokens"
    name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scope: Mapped[str] = mapped_column(String(10))  # read | write
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("scope in ('read','write')", name="scope"),)


class IdempotencyKey(Base, WsEntity):
    __tablename__ = "idempotency_keys"
    scope: Mapped[str] = mapped_column(String(60))
    key: Mapped[str] = mapped_column(String(200))
    request_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict[str, Any]] = mapped_column(JSONB)
    __table_args__ = (UniqueConstraint("workspace_id", "scope", "key"),)


class IngestNonce(Base):
    __tablename__ = "ingest_nonces"
    nonce: Mapped[str] = mapped_column(String(128), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


# ---------------------------------------------------------------- contacts & messages


class Contact(Base, WsEntity):
    __tablename__ = "contacts"
    display_name: Mapped[str] = mapped_column(String(160))
    source: Mapped[str] = mapped_column(String(30), default="manual")
    external_ref_hash: Mapped[str | None] = mapped_column(String(64))
    external_ref_enc: Mapped[str | None] = mapped_column(Text)
    allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    allowed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    professional: Mapped[bool] = mapped_column(Boolean, default=True)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    timezone: Mapped[str | None] = mapped_column(String(64))
    audio_opt_in: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (
        ws_unique("contacts"),
        Index(
            "uq_contacts_ws_source_ref",
            "workspace_id",
            "source",
            "external_ref_hash",
            unique=True,
            postgresql_where=text("external_ref_hash IS NOT NULL"),
        ),
        CheckConstraint("priority between 0 and 10", name="priority"),
    )


class ContactAlias(Base, WsEntity):
    __tablename__ = "contact_aliases"
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    alias: Mapped[str] = mapped_column(String(160))
    __table_args__ = (ws_fk(["contact_id"], "contacts", "CASCADE"),)


class Connection(Base, WsEntity):
    __tablename__ = "connections"
    source: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="disabled")
    desired_state: Mapped[str] = mapped_column(String(20), default="stopped")  # running|stopped|logout
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(60))
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    gap_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    gap_ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    adapter_version: Mapped[str | None] = mapped_column(String(60))
    __table_args__ = (
        ws_unique("connections"),
        UniqueConstraint("workspace_id", "source"),
        CheckConstraint(
            "status in ('disabled','awaiting_qr','connecting','ready','degraded','disconnected','error')",
            name="status",
        ),
    )


class AnalysisWindow(Base, WsEntity):
    __tablename__ = "analysis_windows"
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    state: Mapped[str] = mapped_column(String(20), default="open")  # open|queued|done
    first_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    fast_path: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (
        ws_unique("analysis_windows"),
        ws_fk(["contact_id"], "contacts", "CASCADE"),
        Index(
            "uq_windows_open_contact",
            "workspace_id",
            "contact_id",
            unique=True,
            postgresql_where=text("state = 'open'"),
        ),
    )


class ImportBatch(Base, WsEntity):
    __tablename__ = "import_batches"
    source: Mapped[str] = mapped_column(String(20))  # csv|json|txt_notes|whatsapp_txt
    file_hash: Mapped[str] = mapped_column(String(64))
    filename: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="previewed")
    mapping: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    options: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        ws_unique("import_batches"),
        ws_fk(["contact_id"], "contacts", set_null("contact_id")),
    )


class ImportRow(Base, WsEntity):
    __tablename__ = "import_rows"
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    row_index: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))  # valid|error|duplicate|applied|skipped
    error_code: Mapped[str | None] = mapped_column(String(60))
    data_enc: Mapped[str | None] = mapped_column(Text)
    fingerprint: Mapped[str | None] = mapped_column(String(64))
    entity_type: Mapped[str | None] = mapped_column(String(30))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    __table_args__ = (ws_fk(["batch_id"], "import_batches", "CASCADE"),)


class Message(Base, WsEntity):
    __tablename__ = "messages"
    source: Mapped[str] = mapped_column(String(30))
    connection_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    source_key: Mapped[str] = mapped_column(String(300))
    external_id: Mapped[str] = mapped_column(String(512))
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    direction: Mapped[str] = mapped_column(String(10))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    kind: Mapped[str] = mapped_column(String(20))
    body_enc: Mapped[str | None] = mapped_column(Text)
    reply_to_external_id: Mapped[str | None] = mapped_column(String(512))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    import_batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    window_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    __table_args__ = (
        ws_unique("messages"),
        UniqueConstraint("workspace_id", "source_key", "external_id", name="uq_messages_dedupe"),
        ws_fk(["contact_id"], "contacts", "CASCADE"),
        ws_fk(["connection_id"], "connections", set_null("connection_id")),
        ws_fk(["import_batch_id"], "import_batches", set_null("import_batch_id")),
        ws_fk(["window_id"], "analysis_windows", set_null("window_id")),
        Index("ix_messages_contact_time", "workspace_id", "contact_id", "occurred_at"),
        CheckConstraint("direction in ('incoming','outgoing')", name="direction"),
        CheckConstraint("kind in ('text','audio','image','document','reaction','other')", name="kind"),
    )


class Embedding(Base, WsEntity):
    """Encrypted semantic vector of one source row (ADR-008). Deleted with its source (FK cascade)."""

    __tablename__ = "embeddings"
    source_type: Mapped[str] = mapped_column(String(10))
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    note_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    message_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    content_hash: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(160))
    dim: Mapped[int] = mapped_column(Integer)
    vector_enc: Mapped[bytes] = mapped_column(LargeBinary)
    __table_args__ = (
        ws_fk(["task_id"], "tasks", "CASCADE"),
        ws_fk(["note_id"], "notes", "CASCADE"),
        ws_fk(["event_id"], "calendar_events", "CASCADE"),
        ws_fk(["message_id"], "messages", "CASCADE"),
        UniqueConstraint("workspace_id", "task_id", name="uq_embeddings_task"),
        UniqueConstraint("workspace_id", "note_id", name="uq_embeddings_note"),
        UniqueConstraint("workspace_id", "event_id", name="uq_embeddings_event"),
        UniqueConstraint("workspace_id", "message_id", name="uq_embeddings_message"),
        Index("ix_embeddings_ws_type", "workspace_id", "source_type"),
        CheckConstraint("source_type in ('task','note','event','message')", name="source_type"),
        CheckConstraint("num_nonnulls(task_id, note_id, event_id, message_id) = 1", name="one_source"),
    )


class Media(Base, WsEntity):
    __tablename__ = "media"
    message_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    mime: Mapped[str] = mapped_column(String(80))
    size: Mapped[int] = mapped_column(BigInteger)
    object_key: Mapped[str | None] = mapped_column(String(200))
    checksum: Mapped[str] = mapped_column(String(64))
    transcription_status: Mapped[str] = mapped_column(String(20), default="pending")
    transcript_enc: Mapped[str | None] = mapped_column(Text)
    transcription_error: Mapped[str | None] = mapped_column(String(60))
    retention_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        ws_fk(["message_id"], "messages", "CASCADE"),
        CheckConstraint(
            "transcription_status in ('pending','processing','processed','failed','disabled')",
            name="tstatus",
        ),
    )


# ---------------------------------------------------------------- personal organisation


class Project(Base, WsEntity):
    __tablename__ = "projects"
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="active")
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (
        ws_unique("projects"),
        CheckConstraint("status in ('active','paused','done','archived')", name="status"),
    )


class ProjectContact(Base):
    __tablename__ = "project_contacts"
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    __table_args__ = (
        ws_fk(["project_id"], "projects", "CASCADE"),
        ws_fk(["contact_id"], "contacts", "CASCADE"),
    )


class TaskList(Base, WsEntity):
    __tablename__ = "task_lists"
    name: Mapped[str] = mapped_column(String(120))
    color: Mapped[str | None] = mapped_column(String(20))
    icon: Mapped[str | None] = mapped_column(String(40))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)
    import_batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    __table_args__ = (ws_unique("task_lists"),)


class Task(Base, WsEntity):
    __tablename__ = "tasks"
    list_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    obligation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    origin: Mapped[str] = mapped_column(String(20), default="manual")
    priority: Mapped[str] = mapped_column(String(10), default="normal")
    status: Mapped[str] = mapped_column(String(20), default="open")
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_date: Mapped[date | None] = mapped_column(Date)
    timezone: Mapped[str] = mapped_column(String(64), default="America/Sao_Paulo")
    recurrence_rule: Mapped[str | None] = mapped_column(String(200))
    recurrence_parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    occurrence_key: Mapped[str | None] = mapped_column(String(120))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_sort: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: FAR_FUTURE)
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
    import_batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    external_id: Mapped[str | None] = mapped_column(String(200))
    __table_args__ = (
        ws_unique("tasks"),
        ws_fk(["list_id"], "task_lists", set_null("list_id")),
        ws_fk(["contact_id"], "contacts", set_null("contact_id")),
        ws_fk(["project_id"], "projects", set_null("project_id")),
        ws_fk(["import_batch_id"], "import_batches", set_null("import_batch_id")),
        UniqueConstraint("workspace_id", "occurrence_key", name="uq_tasks_occurrence"),
        CheckConstraint("status in ('open','in_progress','done','cancelled')", name="status"),
        CheckConstraint("priority in ('low','normal','high','urgent')", name="priority"),
        CheckConstraint("origin in ('manual','import','inferred','chat','mcp','recurrence')", name="origin"),
        CheckConstraint("NOT (due_at IS NOT NULL AND due_date IS NOT NULL)", name="one_due"),
        Index("ix_tasks_ws_status_due", "workspace_id", "status", "due_at", "due_date"),
    )


class ChecklistItem(Base, WsEntity):
    __tablename__ = "checklist_items"
    task_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    text: Mapped[str] = mapped_column(String(300))
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (ws_fk(["task_id"], "tasks", "CASCADE"),)


class Note(Base, WsEntity):
    __tablename__ = "notes"
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    import_batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    external_id: Mapped[str | None] = mapped_column(String(200))
    __table_args__ = (
        ws_unique("notes"),
        ws_fk(["contact_id"], "contacts", set_null("contact_id")),
        ws_fk(["project_id"], "projects", set_null("project_id")),
        ws_fk(["task_id"], "tasks", set_null("task_id")),
        ws_fk(["import_batch_id"], "import_batches", set_null("import_batch_id")),
    )


class NoteRevision(Base, WsEntity):
    __tablename__ = "note_revisions"
    note_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    note_version: Mapped[int] = mapped_column(Integer)
    __table_args__ = (ws_fk(["note_id"], "notes", "CASCADE"),)


class CalendarEvent(Base, WsEntity):
    __tablename__ = "calendar_events"
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    all_day: Mapped[bool] = mapped_column(Boolean, default=False)
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)  # exclusive
    timezone: Mapped[str] = mapped_column(String(64), default="America/Sao_Paulo")
    recurrence_rule: Mapped[str | None] = mapped_column(String(200))
    exdates: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    start_sort: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: FAR_FUTURE)
    location: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="confirmed")
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    obligation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    import_batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    external_id: Mapped[str | None] = mapped_column(String(200))
    __table_args__ = (
        ws_unique("calendar_events"),
        ws_fk(["contact_id"], "contacts", set_null("contact_id")),
        ws_fk(["project_id"], "projects", set_null("project_id")),
        ws_fk(["import_batch_id"], "import_batches", set_null("import_batch_id")),
        CheckConstraint("status in ('tentative','confirmed','cancelled')", name="status"),
        CheckConstraint(
            "(all_day AND start_date IS NOT NULL AND end_date IS NOT NULL AND end_date > start_date) OR (NOT all_day AND start_at IS NOT NULL AND end_at IS NOT NULL AND end_at > start_at)",
            name="range",
        ),
    )


class Reminder(Base, WsEntity):
    __tablename__ = "reminders"
    subject: Mapped[str] = mapped_column(String(300))
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    schedule_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    timezone: Mapped[str] = mapped_column(String(64), default="America/Sao_Paulo")
    recurrence_rule: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="active")
    channels: Mapped[list[str]] = mapped_column(ARRAY(Text), default=lambda: ["in_app", "web_push"])
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    critical: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    import_batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    __table_args__ = (
        ws_unique("reminders"),
        ws_fk(["task_id"], "tasks", "CASCADE"),
        ws_fk(["event_id"], "calendar_events", "CASCADE"),
        ws_fk(["import_batch_id"], "import_batches", set_null("import_batch_id")),
        CheckConstraint("status in ('active','paused','cancelled','done')", name="status"),
    )


class ReminderOccurrence(Base, WsEntity):
    __tablename__ = "reminder_occurrences"
    reminder_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    late: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="fired")
    __table_args__ = (
        UniqueConstraint("reminder_id", "scheduled_at"),
        ws_fk(["reminder_id"], "reminders", "CASCADE"),
    )


# ---------------------------------------------------------------- intelligence


class Obligation(Base, WsEntity):
    __tablename__ = "obligations"
    topic: Mapped[str] = mapped_column(String(300))
    topic_key: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20))
    actor: Mapped[str] = mapped_column(String(10))
    speech_act: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30), default="proposed")
    summary: Mapped[str | None] = mapped_column(Text)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_date: Mapped[date | None] = mapped_column(Date)
    deadline_text: Mapped[str | None] = mapped_column(String(200))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    priority_score: Mapped[int] = mapped_column(Integer, default=0)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=True)
    last_evidence_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    waiting_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    followup_alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    user_override: Mapped[bool] = mapped_column(Boolean, default=False)
    engine: Mapped[str] = mapped_column(String(20), default="rules")
    __table_args__ = (
        ws_unique("obligations"),
        ws_fk(["contact_id"], "contacts", "CASCADE"),
        ws_fk(["project_id"], "projects", set_null("project_id")),
        CheckConstraint("actor in ('owner','contact','unknown')", name="actor"),
        CheckConstraint(
            "status in ('proposed','open','waiting','resolution_suggested','resolved','dismissed')",
            name="status",
        ),
        Index("ix_obligations_contact_status", "workspace_id", "contact_id", "status"),
    )


class Evidence(Base, WsEntity):
    __tablename__ = "evidence"
    obligation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    memory_fact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    message_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    note_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    excerpt_enc: Mapped[str | None] = mapped_column(Text)
    source_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        ws_fk(["obligation_id"], "obligations", "CASCADE"),
        ws_fk(["memory_fact_id"], "memory_facts", "CASCADE"),
        ws_fk(["message_id"], "messages", "CASCADE"),
        ws_fk(["note_id"], "notes", "CASCADE"),
        UniqueConstraint("obligation_id", "message_id", name="uq_evidence_obligation_message"),
    )


class Analysis(Base, WsEntity):
    __tablename__ = "analyses"
    window_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    prompt_version: Mapped[str] = mapped_column(String(40))
    engine: Mapped[str] = mapped_column(String(20))
    model_id: Mapped[str | None] = mapped_column(String(120))
    input_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    state: Mapped[str] = mapped_column(String(20), default="pending")
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(60))
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (
        UniqueConstraint("window_id", "input_hash", "prompt_version"),
        ws_fk(["window_id"], "analysis_windows", "CASCADE"),
        CheckConstraint("state in ('pending','running','success','failed','skipped')", name="state"),
    )


class Alert(Base, WsEntity):
    __tablename__ = "alerts"
    obligation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    dedupe_key: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(20))
    priority: Mapped[int] = mapped_column(Integer)
    band: Mapped[str] = mapped_column(String(10))
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(20), default="unread")
    snooze_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    count: Mapped[int] = mapped_column(Integer, default=1)
    last_event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_notified_band: Mapped[str | None] = mapped_column(String(10))
    engine: Mapped[str] = mapped_column(String(20), default="rules")
    __table_args__ = (
        ws_unique("alerts"),
        ws_fk(["obligation_id"], "obligations", "CASCADE"),
        ws_fk(["contact_id"], "contacts", "CASCADE"),
        Index(
            "uq_alerts_active_dedupe",
            "workspace_id",
            "dedupe_key",
            unique=True,
            postgresql_where=text("state in ('unread','read','snoozed')"),
        ),
        CheckConstraint("state in ('unread','read','snoozed','resolved','archived')", name="state"),
        CheckConstraint("band in ('critical','high','moderate','low')", name="band"),
        Index("ix_alerts_ws_state", "workspace_id", "state", "priority"),
    )


class MemoryFact(Base, WsEntity):
    """A memory note (Obsidian-like): titled Markdown body with [[wikilinks]], kind, tags,
    provenance and status. Notes written by the assistant/MCP start as hypotheses
    (status `inferred`) and only count as facts after the owner confirms them."""

    __tablename__ = "memory_facts"
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    title: Mapped[str] = mapped_column(String(200))
    fact: Mapped[str] = mapped_column(Text)  # Markdown body
    kind: Mapped[str] = mapped_column(String(20), default="fact")
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    origin: Mapped[str] = mapped_column(String(20), default="user")
    source_type: Mapped[str] = mapped_column(String(20))  # message|note|user|chat|mcp
    source_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="inferred")
    user_override: Mapped[bool] = mapped_column(Boolean, default=False)
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (
        ws_unique("memory_facts"),
        ws_fk(["contact_id"], "contacts", "CASCADE"),
        ws_fk(["project_id"], "projects", "CASCADE"),
        ws_fk(["supersedes_id"], "memory_facts", set_null("supersedes_id")),
        Index("ix_memory_facts_ws_status", "workspace_id", "status"),
        CheckConstraint("status in ('inferred','confirmed','rejected','superseded')", name="status"),
        CheckConstraint("kind in ('fact','decision','preference','lesson','person','commitment')", name="kind"),
        CheckConstraint("origin in ('user','assistant','mcp','rules','llm')", name="origin"),
    )


class MemoryLink(Base, WsEntity):
    """Declared, typed relation between two memories (rendered as a wikilink in exports)."""

    __tablename__ = "memory_links"
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    type: Mapped[str] = mapped_column(String(20))
    rationale: Mapped[str | None] = mapped_column(String(300))
    origin: Mapped[str] = mapped_column(String(20), default="user")
    __table_args__ = (
        ws_fk(["source_id"], "memory_facts", "CASCADE"),
        ws_fk(["target_id"], "memory_facts", "CASCADE"),
        UniqueConstraint("workspace_id", "source_id", "target_id", "type", name="uq_memory_links_edge"),
        CheckConstraint("type in ('supports','contradicts','depends_on','related_to')", name="type"),
        CheckConstraint("source_id <> target_id", name="no_self"),
        CheckConstraint("origin in ('user','assistant','mcp','rules','llm')", name="origin"),
    )


class Feedback(Base, WsEntity):
    __tablename__ = "feedback"
    entity_type: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    type: Mapped[str] = mapped_column(String(20))
    correction: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (CheckConstraint("type in ('irrelevant','incorrect','important','corrected')", name="type"),)


# ---------------------------------------------------------------- notifications & reliability


class Notification(Base, WsEntity):
    __tablename__ = "notifications"
    event_id: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(10), default="moderate")
    entity_type: Mapped[str | None] = mapped_column(String(30))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    link: Mapped[str | None] = mapped_column(String(300))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (ws_unique("notifications"), UniqueConstraint("workspace_id", "event_id"))


class Delivery(Base, WsEntity):
    __tablename__ = "deliveries"
    notification_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    channel: Mapped[str] = mapped_column(String(20))
    destination: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_ref: Mapped[str | None] = mapped_column(String(200))
    last_error_code: Mapped[str | None] = mapped_column(String(60))
    __table_args__ = (
        UniqueConstraint("notification_id", "channel", "destination"),
        ws_fk(["notification_id"], "notifications", "CASCADE"),
        CheckConstraint("channel in ('in_app','web_push','grok')", name="channel"),
        CheckConstraint("status in ('pending','accepted','failed','dead','skipped')", name="status"),
    )


class PushSubscription(Base, WsEntity):
    __tablename__ = "push_subscriptions"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    endpoint_hash: Mapped[str] = mapped_column(String(64), unique=True)
    endpoint_enc: Mapped[str] = mapped_column(Text)
    p256dh_enc: Mapped[str] = mapped_column(Text)
    auth_enc: Mapped[str] = mapped_column(Text)
    user_agent: Mapped[str | None] = mapped_column(String(200))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Outbox(Base):
    __tablename__ = "outbox"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    state: Mapped[str] = mapped_column(String(20), default="pending")
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_retry_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(60))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        CheckConstraint("state in ('pending','published','processing','done','dead')", name="state"),
        Index("ix_outbox_state_retry", "state", "next_retry_at"),
    )


class JobRun(Base):
    __tablename__ = "job_runs"
    name: Mapped[str] = mapped_column(String(60), primary_key=True)
    last_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(20))
    last_error_code: Mapped[str | None] = mapped_column(String(60))
    runs: Mapped[int] = mapped_column(BigInteger, default=0)


class ScheduledOccurrence(Base, WsEntity):
    """Idempotency keys for scheduler-generated events (briefings, follow-ups, pre-meeting)."""

    __tablename__ = "scheduled_occurrences"
    kind: Mapped[str] = mapped_column(String(30))
    key: Mapped[str] = mapped_column(String(200))
    __table_args__ = (UniqueConstraint("workspace_id", "kind", "key"),)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(80))
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(80))
    outcome: Mapped[str] = mapped_column(String(20), default="ok")
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class UsageDaily(Base):
    __tablename__ = "usage_daily"
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    tokens_in: Mapped[int] = mapped_column(BigInteger, default=0)
    tokens_out: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)


# ---------------------------------------------------------------- assistant chat


class ChatSession(Base, WsEntity):
    __tablename__ = "chat_sessions"
    title: Mapped[str] = mapped_column(String(160))
    __table_args__ = (ws_unique("chat_sessions"),)


class ChatMessage(Base, WsEntity):
    __tablename__ = "chat_messages"
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    role: Mapped[str] = mapped_column(String(12))
    content_enc: Mapped[str] = mapped_column(Text)
    refs: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    engine: Mapped[str] = mapped_column(String(20), default="rules")
    __table_args__ = (ws_fk(["session_id"], "chat_sessions", "CASCADE"),)


class ChatAction(Base, WsEntity):
    __tablename__ = "chat_actions"
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    tool: Mapped[str] = mapped_column(String(40))
    args: Mapped[dict[str, Any]] = mapped_column(JSONB)
    description: Mapped[str] = mapped_column(String(400))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    __table_args__ = (
        ws_fk(["session_id"], "chat_sessions", "CASCADE"),
        CheckConstraint("status in ('pending','executed','cancelled','failed')", name="status"),
    )
