"""Semantic search (R19, ADR-008): embeddings client, indexer and vector ranking.

Vectors are produced by an OpenAI-compatible `/embeddings` endpoint: the private
`embedder` service (EMBEDDINGS_MODE=local, default when enabled; nothing leaves
the server) or an external provider such as Gemini (EMBEDDINGS_MODE=provider,
budgeted like the LLM). Vectors are L2-normalised, stored encrypted per row and
deleted with their source (FK cascade); rows whose source is no longer eligible
(note in the trash, message of a revoked contact, older than the scan bound)
are removed by the indexer. Ranking is a bounded in-process cosine scan: one
owner per workspace keeps the set small, so no vector extension is needed.
"""

from __future__ import annotations

import logging
import math
import operator
import struct
import time
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from junin.db import get_engine
from junin.intelligence import llm
from junin.models import CalendarEvent, Contact, Embedding, Message, Note, Task, Workspace
from junin.security.crypto import content_hash, decrypt, decrypt_bytes, encrypt_bytes
from junin.services.runtime import effective

log = logging.getLogger("junin.semantic")

MESSAGE_LIMIT = 3000  # same bound as text search over messages (ADR-004)
ROW_LIMIT = 2000  # most recent tasks/notes/events indexed per type
BATCH = 32
MAX_CHARS = 2000
# Calibrated with the default local model on pt-BR samples (ADR-008): absolute
# cosine scores of right and wrong matches overlap, but the ranking is good,
# so only hits close to the best one are kept, above a floor.
MIN_SCORE = 0.30
MARGIN = 0.06
LOCK_KEY = 0x4A554E494E5345  # "JUNINSE"
SOURCE_TYPES = ("task", "note", "event", "message")
_COLUMN = {"task": "task_id", "note": "note_id", "event": "event_id", "message": "message_id"}


class EmbeddingError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class EmbedResult:
    vectors: list[list[float]]
    model: str
    tokens: int


class Embedder:
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        s = effective()
        self.mode = s.embeddings_mode
        self.url = s.embeddings_url.rstrip("/")
        self.model = s.embeddings_model
        self.key = s.embeddings_key
        self.dimensions = s.embeddings_dimensions
        self.timeout = s.embeddings_timeout_seconds
        self.transport = transport

    def embed(self, texts: list[str]) -> EmbedResult:
        body: dict[str, Any] = {"model": self.model, "input": texts}
        if self.dimensions:
            body["dimensions"] = self.dimensions
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport, follow_redirects=False) as client:
                resp = client.post(f"{self.url}/embeddings", json=body, headers={"Authorization": f"Bearer {self.key}"})
        except httpx.TimeoutException as exc:
            raise EmbeddingError("timeout") from exc
        except httpx.HTTPError as exc:
            raise EmbeddingError("network") from exc
        if resp.status_code != 200:
            raise EmbeddingError(f"http_{resp.status_code}")
        try:
            raw = resp.json()
            items = sorted(raw["data"], key=lambda d: int(d["index"]))
            vectors = [_normalise([float(x) for x in d["embedding"]]) for d in items]
        except (KeyError, TypeError, ValueError) as exc:
            raise EmbeddingError("invalid_response") from exc
        if len(vectors) != len(texts) or not vectors or len({len(v) for v in vectors}) != 1:
            raise EmbeddingError("invalid_response")
        usage = raw.get("usage") or {}
        return EmbedResult(vectors, str(raw.get("model") or self.model), int(usage.get("prompt_tokens") or usage.get("total_tokens") or 0))


_override: Embedder | None = None


def set_embedder_override(e: Embedder | None) -> None:
    """Test hook only (fake transport in tests)."""
    global _override
    _override = e


def get_embedder() -> Embedder | None:
    if _override is not None:
        return _override
    return Embedder() if effective().embeddings_configured else None


def _normalise(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v))
    if n == 0 or math.isnan(n):
        raise EmbeddingError("invalid_vector")
    return [x / n for x in v]


def _pack(v: list[float]) -> bytes:
    return struct.pack(f"<{len(v)}f", *v)


def _unpack(b: bytes) -> list[float]:
    return list(struct.unpack(f"<{len(b) // 4}f", b))


def _aad(ws: uuid.UUID, source_type: str, source_id: uuid.UUID) -> str:
    return f"{ws}:embedding:{source_type}:{source_id}"


def _source_id(e: Embedding) -> uuid.UUID:
    sid = getattr(e, _COLUMN[e.source_type])
    assert sid is not None
    return uuid.UUID(str(sid))


def _clip(*parts: str | None) -> str:
    return "\n".join(p.strip() for p in parts if p and p.strip())[:MAX_CHARS]


def _allowed_contacts(ws: uuid.UUID) -> Any:
    return select(Contact.id).where(Contact.workspace_id == ws, Contact.allowed.is_(True), Contact.blocked_at.is_(None))


def eligible_sources(db: Session, ws: uuid.UUID) -> dict[tuple[str, uuid.UUID], str]:
    """Current text of every row that may be indexed. Anything else must not have a vector."""
    out: dict[tuple[str, uuid.UUID], str] = {}
    for t in db.scalars(select(Task).where(Task.workspace_id == ws).order_by(Task.updated_at.desc()).limit(ROW_LIMIT)):
        out[("task", t.id)] = _clip(t.title, t.description)
    for n in db.scalars(select(Note).where(Note.workspace_id == ws, Note.deleted_at.is_(None)).order_by(Note.updated_at.desc()).limit(ROW_LIMIT)):
        out[("note", n.id)] = _clip(n.title, n.body)
    for e in db.scalars(select(CalendarEvent).where(CalendarEvent.workspace_id == ws).order_by(CalendarEvent.updated_at.desc()).limit(ROW_LIMIT)):
        out[("event", e.id)] = _clip(e.title, e.description, e.location)
    msgs = select(Message).where(Message.workspace_id == ws, Message.deleted_at.is_(None), Message.body_enc.is_not(None), Message.contact_id.in_(_allowed_contacts(ws)))
    for m in db.scalars(msgs.order_by(Message.occurred_at.desc()).limit(MESSAGE_LIMIT)):
        out[("message", m.id)] = _clip(decrypt(m.body_enc, f"{ws}:message"))
    return {k: v for k, v in out.items() if len(v) >= 3}


def _can_spend(db: Session, ws: uuid.UUID, mode: str) -> bool:
    if mode != "provider":
        return True
    ok, _ = llm.budget_status(db, ws)
    return ok


def index_workspace(db: Session, ws: uuid.UUID, embedder: Embedder, max_new: int = 256) -> dict[str, int]:
    """Bring the workspace's vectors in line with its eligible content. Caller commits."""
    sources = eligible_sources(db, ws)
    existing = {(e.source_type, _source_id(e)): e for e in db.scalars(select(Embedding).where(Embedding.workspace_id == ws))}
    removed = 0
    for key, stale in existing.items():
        if key not in sources:
            db.delete(stale)
            removed += 1
    todo: list[tuple[tuple[str, uuid.UUID], str, str]] = []
    for key, body in sources.items():
        h = content_hash(body)
        current = existing.get(key)
        if current is None or current.content_hash != h or current.model != embedder.model:
            todo.append((key, body, h))
    todo = todo[:max_new]
    added = 0
    for i in range(0, len(todo), BATCH):
        if not _can_spend(db, ws, embedder.mode):
            break
        chunk = todo[i : i + BATCH]
        try:
            res = embedder.embed([body for _, body, _ in chunk])
        except EmbeddingError:
            if embedder.mode == "provider":
                llm.record_usage(db, ws, 0, 0, error=True)
            raise
        if embedder.mode == "provider":
            llm.record_usage(db, ws, res.tokens, 0)
        for ((stype, sid), _, h), vec in zip(chunk, res.vectors, strict=True):
            row = existing.get((stype, sid))
            if row is None:
                row = Embedding(workspace_id=ws, source_type=stype, **{_COLUMN[stype]: sid})
                db.add(row)
            row.content_hash = h
            row.model = embedder.model
            row.dim = len(vec)
            row.vector_enc = encrypt_bytes(_pack(vec), _aad(ws, stype, sid))
            added += 1
    db.flush()
    return {"embedded": added, "removed": removed, "pending": max(0, len(todo) - added)}


def drop_all(db: Session, ws: uuid.UUID | None = None) -> int:
    stmt = delete(Embedding) if ws is None else delete(Embedding).where(Embedding.workspace_id == ws)
    return int(db.execute(stmt).rowcount or 0)  # type: ignore[attr-defined]


def drop_contact(db: Session, ws: uuid.UUID, contact_id: uuid.UUID) -> int:
    """Consent revoked or contact blocked: its message vectors go at once, not at the next pass."""
    ids = select(Message.id).where(Message.workspace_id == ws, Message.contact_id == contact_id)
    return int(db.execute(delete(Embedding).where(Embedding.workspace_id == ws, Embedding.message_id.in_(ids))).rowcount or 0)  # type: ignore[attr-defined]


def run_indexer(db: Session) -> dict[str, int]:
    """One indexing pass over every workspace, single instance.

    The advisory lock lives on its own connection: the session commits per
    workspace and may hand back a different pooled connection afterwards, so an
    unlock through the session could miss the lock and leave it held forever.
    """
    with get_engine().connect() as lock_conn:
        if not lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY}).scalar():
            lock_conn.rollback()
            return {}
        lock_conn.commit()
        try:
            return _run_indexer(db)
        finally:
            db.rollback()
            lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
            lock_conn.commit()


def _run_indexer(db: Session) -> dict[str, int]:
    embedder = get_embedder()
    if embedder is None:
        # Disabled: vectors from an earlier configuration are personal data with no purpose left.
        out = {"removed": drop_all(db)}
        db.commit()
        return out
    total = {"embedded": 0, "removed": 0, "pending": 0, "errors": 0}
    for ws in db.scalars(select(Workspace.id)).all():
        try:
            for k, v in index_workspace(db, ws, embedder).items():
                total[k] += v
            db.commit()
        except EmbeddingError as exc:
            db.commit()  # keeps the recorded error usage and removals done so far
            total["errors"] += 1
            log.warning("embedding_index_failed", extra={"error_code": exc.code})
    return total


@dataclass
class SemanticHit:
    source_type: str
    source_id: uuid.UUID
    score: float


def _dot(a: Iterable[float], b: Iterable[float]) -> float:
    return float(sum(map(operator.mul, a, b)))


def rank(db: Session, ws: uuid.UUID, query: str, types: set[str], embedder: Embedder, k: int = 5) -> list[SemanticHit]:
    """Top-k sources by cosine similarity to the query. Raises EmbeddingError if unavailable."""
    wanted = [t for t in SOURCE_TYPES if t in types]
    if not wanted:
        return []
    if not _can_spend(db, ws, embedder.mode):
        raise EmbeddingError("budget")
    started = time.monotonic()
    res = embedder.embed([query[:MAX_CHARS]])
    if embedder.mode == "provider":
        llm.record_usage(db, ws, res.tokens, 0)
    qv = res.vectors[0]
    hits: list[SemanticHit] = []
    rows = db.scalars(select(Embedding).where(Embedding.workspace_id == ws, Embedding.source_type.in_(wanted), Embedding.model == embedder.model, Embedding.dim == len(qv)))
    for e in rows:
        sid = _source_id(e)
        vec = _unpack(decrypt_bytes(e.vector_enc, _aad(ws, e.source_type, sid)))
        score = _dot(qv, vec)
        if score >= MIN_SCORE:
            hits.append(SemanticHit(e.source_type, sid, score))
    hits.sort(key=lambda h: h.score, reverse=True)
    if hits:
        cutoff = hits[0].score - MARGIN
        hits = [h for h in hits if h.score >= cutoff]
    log.info("semantic_rank", extra={"candidates": len(hits), "ms": int((time.monotonic() - started) * 1000)})
    return hits[:k]
