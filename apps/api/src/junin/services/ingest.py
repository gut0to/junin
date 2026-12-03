"""Authorized message ingestion (R02/R03).

The envelope is validated against the canonical JSON Schema, eligibility is
re-checked server-side (direct chat only, contact explicitly allowed and not
blocked) and nothing from a rejected envelope is persisted or analysed.
Message + outbox event are inserted in the same transaction; duplicates are
detected by (workspace, source_key, external_id).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any

import jsonschema
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from junin.models import Connection, Contact, Message, Outbox
from junin.paths import CONTRACTS_DIR
from junin.security.crypto import encrypt, lookup_hash
from junin.timeutil import utcnow


@lru_cache(maxsize=1)
def envelope_validator() -> jsonschema.Draft202012Validator:
    schema = json.loads((CONTRACTS_DIR / "message-envelope.schema.json").read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())


@dataclass
class IngestResult:
    status: str  # created | duplicate | rejected
    code: str | None = None
    message_id: uuid.UUID | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"status": self.status, "code": self.code, "message_id": str(self.message_id) if self.message_id else None}


SOURCE_CONTACT = {"whatsapp_web": "whatsapp", "authorized_import": "whatsapp", "fixture": "whatsapp"}


def find_contact(db: Session, workspace_id: uuid.UUID, source: str, external_ref: str) -> Contact | None:
    return db.scalar(
        select(Contact).where(
            Contact.workspace_id == workspace_id,
            Contact.source == source,
            Contact.external_ref_hash == lookup_hash(external_ref),
        )
    )


def ingest_envelope(
    db: Session,
    workspace_id: uuid.UUID,
    env: dict[str, Any],
    connection: Connection | None = None,
    import_batch_id: uuid.UUID | None = None,
    contact_override: Contact | None = None,
    analyze: bool = True,
) -> IngestResult:
    """Validate and persist one envelope inside the caller's transaction (savepoint)."""
    errors = sorted(envelope_validator().iter_errors(env), key=lambda e: list(e.path))
    if errors:
        field = errors[0].path[0] if errors[0].path else "envelope"
        code = "not_direct_chat" if field == "chat_kind" else f"invalid_{field}"
        return IngestResult("rejected", code)
    if env["source"] == "fixture":
        from junin.config import get_settings

        if get_settings().is_production or not get_settings().fixture_mode:
            return IngestResult("rejected", "fixture_disabled")
    try:
        occurred = datetime.fromisoformat(env["occurred_at"].replace("Z", "+00:00"))
    except ValueError:
        return IngestResult("rejected", "invalid_occurred_at")
    if occurred.tzinfo is None:
        return IngestResult("rejected", "timestamp_without_timezone")
    if occurred > utcnow() + timedelta(minutes=10):
        return IngestResult("rejected", "timestamp_in_future")

    contact = contact_override or find_contact(db, workspace_id, SOURCE_CONTACT[env["source"]], env["contact_external_ref"])
    if contact is None:
        return IngestResult("rejected", "contact_not_allowed")
    if not contact.allowed or contact.blocked_at is not None:
        return IngestResult("rejected", "contact_not_allowed")
    if connection is not None:
        if str(connection.id) != env["connection_id"]:
            return IngestResult("rejected", "connection_mismatch")
        source_key = f"conn:{connection.id}"
    else:
        source_key = f"{env['source']}:{contact.id}"
    body = env.get("body")
    kind = env["kind"]
    msg_id = uuid.uuid4()
    now = utcnow()
    with db.begin_nested():
        inserted = db.execute(
            insert(Message)
            .values(
                id=msg_id,
                workspace_id=workspace_id,
                source=env["source"],
                connection_id=connection.id if connection else None,
                source_key=source_key,
                external_id=env["external_id"],
                contact_id=contact.id,
                direction=env["direction"],
                occurred_at=occurred,
                received_at=now,
                kind=kind,
                body_enc=encrypt(body, f"{workspace_id}:message") if body else None,
                reply_to_external_id=env.get("reply_to_external_id"),
                import_batch_id=import_batch_id,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_messages_dedupe")
            .returning(Message.id)
        ).scalar()
        if inserted is None:
            existing = db.scalar(select(Message.id).where(Message.workspace_id == workspace_id, Message.source_key == source_key, Message.external_id == env["external_id"]))
            return IngestResult("duplicate", None, existing)
        if not analyze:
            return IngestResult("created", None, msg_id)
        db.execute(
            insert(Outbox)
            .values(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                type="message.ingested",
                entity_id=msg_id,
                idempotency_key=f"message:{msg_id}",
                state="pending",
                next_retry_at=now,
                payload={},
                created_at=now,
                attempts=0,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )
    if connection is not None:
        connection.last_event_at = now
    return IngestResult("created", None, msg_id)
