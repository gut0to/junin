from __future__ import annotations

from collections.abc import Callable

from sqlalchemy.orm import Session

from junin.intelligence import pipeline
from junin.models import Outbox


def _message_ingested(db: Session, row: Outbox) -> None:
    assert row.entity_id is not None
    pipeline.assign_window(db, row.entity_id)


def _analyze_window(db: Session, row: Outbox) -> None:
    assert row.entity_id is not None
    pipeline.analyze_window(db, row.entity_id)


def _transcribe(db: Session, row: Outbox) -> None:
    from junin.services.media import transcribe_media

    assert row.entity_id is not None
    transcribe_media(db, row.entity_id)


HANDLERS: dict[str, Callable[[Session, Outbox], None]] = {
    "message.ingested": _message_ingested,
    "analyze_window": _analyze_window,
    "media.transcribe": _transcribe,
}
