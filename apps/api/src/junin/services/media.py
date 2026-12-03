"""Authorized audio: validated, encrypted at rest, optional local transcription (R18)."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from pathlib import Path

import httpx
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from junin.config import get_settings
from junin.models import Media, Message, Outbox
from junin.security.crypto import decrypt_bytes, encrypt, encrypt_bytes, sha256_hex
from junin.timeutil import utcnow

log = logging.getLogger("junin.media")

AUDIO_MAGIC: list[tuple[str, bytes, int]] = [
    ("audio/ogg", b"OggS", 0),
    ("audio/wav", b"RIFF", 0),
    ("audio/mpeg", b"ID3", 0),
    ("audio/webm", b"\x1a\x45\xdf\xa3", 0),
    ("audio/amr", b"#!AMR", 0),
]


def sniff_audio(data: bytes) -> str | None:
    """Detect audio type from content, never from the declared extension/MIME."""
    for mime, magic, offset in AUDIO_MAGIC:
        if data[offset : offset + len(magic)] == magic:
            if mime == "audio/wav" and data[8:12] != b"WAVE":
                continue
            return mime
    if len(data) > 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0:
        return "audio/mpeg"
    if data[4:8] == b"ftyp" and data[8:12] in (b"M4A ", b"mp42", b"isom", b"M4B "):
        return "audio/mp4"
    return None


class MediaRejected(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def store_audio(db: Session, message: Message, data: bytes, declared_seconds: int | None) -> Media:
    s = get_settings()
    if not s.wa_audio_enabled:
        raise MediaRejected("audio_disabled")
    if len(data) == 0 or len(data) > s.media_max_bytes:
        raise MediaRejected("size_limit")
    if declared_seconds is not None and declared_seconds > s.media_max_seconds:
        raise MediaRejected("duration_limit")
    mime = sniff_audio(data)
    if mime is None:
        raise MediaRejected("unsupported_media")
    key = f"{message.workspace_id}/{uuid.uuid4()}.bin"
    path = Path(s.media_dir) / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encrypt_bytes(data, f"{message.workspace_id}:media"))
    status = "pending" if s.transcriber_url else "disabled"
    m = Media(workspace_id=message.workspace_id, message_id=message.id, mime=mime, size=len(data), object_key=key, checksum=sha256_hex(data), transcription_status=status)
    if status == "disabled":
        m.retention_at = utcnow() + timedelta(hours=s.retention_audio_hours)
    db.add(m)
    db.flush()
    if status == "pending":
        enqueue_transcription(db, m, 1)
    return m


def enqueue_transcription(db: Session, m: Media, attempt: int) -> None:
    now = utcnow()
    db.execute(
        insert(Outbox)
        .values(
            id=uuid.uuid4(),
            workspace_id=m.workspace_id,
            type="media.transcribe",
            entity_id=m.id,
            idempotency_key=f"transcribe:{m.id}:{attempt}",
            state="pending",
            next_retry_at=now,
            payload={},
            created_at=now,
            attempts=0,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )


def transcribe_media(db: Session, media_id: uuid.UUID) -> str:
    s = get_settings()
    m = db.get(Media, media_id)
    if m is None or m.transcription_status in ("processed", "disabled"):
        return "skip"
    if not s.transcriber_url or not m.object_key:
        m.transcription_status = "disabled" if not s.transcriber_url else "failed"
        m.transcription_error = "no_transcriber" if not s.transcriber_url else "binary_missing"
        return m.transcription_status
    path = Path(s.media_dir) / m.object_key
    data = decrypt_bytes(path.read_bytes(), f"{m.workspace_id}:media")
    m.transcription_status = "processing"
    try:
        with httpx.Client(timeout=300.0) as client:
            resp = client.post(
                s.transcriber_url.rstrip("/") + "/transcribe",
                files={"file": ("audio", data, m.mime)},
                headers={"Authorization": f"Bearer {s.wa_service_token}"},
            )
        if resp.status_code != 200:
            raise RuntimeError(f"http_{resp.status_code}")
        text = str(resp.json().get("text", "")).strip()
    except Exception as exc:  # noqa: BLE001
        m.transcription_status = "failed"
        m.transcription_error = (str(exc) if str(exc).startswith("http_") else type(exc).__name__)[:60]
        return "failed"
    m.transcription_status = "processed"
    m.transcription_error = None
    m.transcript_enc = encrypt(text, f"{m.workspace_id}:transcript") if text else None
    m.retention_at = utcnow() + timedelta(hours=s.retention_audio_hours)
    msg = db.get(Message, m.message_id)
    if msg is not None and text and msg.body_enc is None:
        msg.body_enc = encrypt(f"[transcrição de áudio] {text}", f"{msg.workspace_id}:message")
        msg.window_id = None
        now = utcnow()
        db.execute(
            insert(Outbox)
            .values(
                id=uuid.uuid4(),
                workspace_id=msg.workspace_id,
                type="message.ingested",
                entity_id=msg.id,
                idempotency_key=f"message:{msg.id}:transcribed",
                state="pending",
                next_retry_at=now,
                payload={},
                created_at=now,
                attempts=0,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )
    return "processed"
