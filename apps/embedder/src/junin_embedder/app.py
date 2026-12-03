"""Junin local embedding service (semantic search, R19).

POST /v1/embeddings with `Authorization: Bearer <WA_SERVICE_TOKEN>` and an
OpenAI-compatible body `{"input": [...], "model": "..."}` returns
`{"data": [{"index": i, "embedding": [...]}], "model": ..., "usage": {...}}`.
A small multilingual CPU model (fastembed/ONNX); texts are processed in memory,
never stored or logged. Runs only on the private compose network (profile `semantic`).
"""

from __future__ import annotations

import hmac
import logging
import os
import threading
from typing import Protocol

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

log = logging.getLogger("junin.embedder")

DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MAX_INPUTS = 64
MAX_CHARS = 4000


class Engine(Protocol):
    model_id: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class FastEmbedEngine:
    """fastembed (ONNX Runtime, CPU); the model is loaded once, lazily."""

    def __init__(self, model: str, cache_dir: str | None = None) -> None:
        self.model_id = model
        self._cache_dir = cache_dir
        self._model: object | None = None
        self._lock = threading.Lock()

    def _load(self) -> object:
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding

                # In compose the model is fetched once by `embedder-model` and then loaded offline.
                self._model = TextEmbedding(self.model_id, cache_dir=self._cache_dir, threads=int(os.environ.get("EMBEDDER_THREADS", "2")))
            return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        return [[float(x) for x in vec] for vec in model.embed(texts, batch_size=16)]  # type: ignore[attr-defined]


_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = FastEmbedEngine(os.environ.get("EMBEDDER_MODEL", DEFAULT_MODEL), os.environ.get("EMBEDDER_CACHE_DIR") or None)
    return _engine


def require_token(authorization: str = Header("")) -> None:
    expected = os.environ.get("WA_SERVICE_TOKEN", "")
    if len(expected) < 24:
        raise HTTPException(503, "embedder_not_configured")
    sent = authorization.removeprefix("Bearer ").strip()
    if not sent or not hmac.compare_digest(sent, expected):
        raise HTTPException(401, "unauthorized")


class EmbeddingsIn(BaseModel):
    input: list[str] = Field(min_length=1, max_length=MAX_INPUTS)
    model: str | None = None


class EmbeddingItem(BaseModel):
    object: str = "embedding"
    index: int
    embedding: list[float]


class Usage(BaseModel):
    prompt_tokens: int
    total_tokens: int


class EmbeddingsOut(BaseModel):
    object: str = "list"
    data: list[EmbeddingItem]
    model: str
    usage: Usage


app = FastAPI(title="Junin Embedder", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/embeddings", dependencies=[Depends(require_token)])
def embeddings(body: EmbeddingsIn, engine: Engine = Depends(get_engine)) -> EmbeddingsOut:
    if body.model and body.model != engine.model_id:
        raise HTTPException(422, "model_not_available")
    texts = [t[:MAX_CHARS] for t in body.input]
    if any(not t.strip() for t in texts):
        raise HTTPException(422, "empty_input")
    try:
        vectors = engine.embed(texts)
    except Exception as exc:  # report a code, never the text
        log.error("embedding_failed", extra={"error_type": type(exc).__name__})
        raise HTTPException(500, "embedding_failed") from exc
    approx_tokens = sum(max(1, len(t) // 4) for t in texts)
    return EmbeddingsOut(
        data=[EmbeddingItem(index=i, embedding=v) for i, v in enumerate(vectors)],
        model=engine.model_id,
        usage=Usage(prompt_tokens=approx_tokens, total_tokens=approx_tokens),
    )
