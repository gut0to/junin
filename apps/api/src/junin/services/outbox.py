"""Transactional outbox: dispatch, leased processing and reconciliation.

At-least-once by design: a row may be published several times (Redis down,
reconciliation after an expired lease); processing claims a lease atomically
and handlers are idempotent, so duplicates never create duplicate effects.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import or_, select, text, update
from sqlalchemy.orm import Session

from junin.config import get_settings
from junin.models import Outbox
from junin.services.notifications import backoff
from junin.timeutil import utcnow

log = logging.getLogger("junin.outbox")
MAX_ATTEMPTS = 8
Publisher = Callable[[uuid.UUID], None]


def dispatch(db: Session, publish: Publisher, limit: int = 200) -> int:
    """Publish pending rows. If the broker fails, rows stay pending for the next tick."""
    now = utcnow()
    rows = db.scalars(select(Outbox).where(Outbox.state == "pending", Outbox.next_retry_at <= now).order_by(Outbox.created_at).limit(limit).with_for_update(skip_locked=True)).all()
    sent = 0
    for row in rows:
        try:
            publish(row.id)
        except Exception as exc:  # noqa: BLE001 - broker unavailable
            log.warning("outbox_publish_failed", extra={"code": type(exc).__name__})
            break
        row.state = "published"
        row.published_at = now
        sent += 1
    db.commit()
    return sent


def reconcile(db: Session) -> int:
    """Return stuck work to pending: expired leases and published-but-never-processed rows."""
    now = utcnow()
    lease = timedelta(seconds=get_settings().outbox_lease_seconds)
    result = db.execute(
        update(Outbox)
        .where(
            or_(
                (Outbox.state == "processing") & (Outbox.lease_until < now),
                (Outbox.state == "published") & (Outbox.published_at < now - lease),
            )
        )
        .values(state="pending", lease_until=None, next_retry_at=now)
    )
    db.commit()
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def claim(db: Session, outbox_id: uuid.UUID) -> Outbox | None:
    now = utcnow()
    lease = get_settings().outbox_lease_seconds
    row = db.execute(
        text(
            """
            UPDATE outbox SET state='processing', lease_until=:lease, attempts=attempts+1
            WHERE id=:id AND (state IN ('pending','published') OR (state='processing' AND lease_until < :now))
            RETURNING id
            """
        ),
        {"id": outbox_id, "now": now, "lease": now + timedelta(seconds=lease)},
    ).first()
    db.commit()
    if row is None:
        return None
    return db.get(Outbox, outbox_id)


def process(db: Session, outbox_id: uuid.UUID) -> str:
    from junin.worker.handlers import HANDLERS

    row = claim(db, outbox_id)
    if row is None:
        return "not_claimed"
    handler = HANDLERS.get(row.type)
    try:
        if handler is None:
            raise RuntimeError("unknown_type")
        handler(db, row)
        row.state = "done"
        row.processed_at = utcnow()
        row.lease_until = None
        row.last_error_code = None
        db.commit()
        return "done"
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        row = db.get(Outbox, outbox_id)
        assert row is not None
        row.last_error_code = type(exc).__name__[:60]
        row.lease_until = None
        if row.attempts >= MAX_ATTEMPTS:
            row.state = "dead"
        else:
            row.state = "pending"
            row.next_retry_at = utcnow() + backoff(row.attempts)
        db.commit()
        log.warning("outbox_failed", extra={"outbox_id": str(outbox_id), "type": row.type, "code": row.last_error_code})
        return row.state
