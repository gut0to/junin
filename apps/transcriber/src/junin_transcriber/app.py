"""Junin transcription service.

POST /transcribe (multipart `file`) with `Authorization: Bearer <WA_SERVICE_TOKEN>`
returns `{"text": "..."}`. Audio is processed in memory/temp file and never kept.
Runs only on the private compose network (profile `audio`).
"""

from __future__ import annotations

import hmac
import logging
import os
import tempfile
import threading
from typing import Protocol

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile

log = logging.getLogger("junin.transcriber")

MAX_BYTES = int(os.environ.get("TRANSCRIBER_MAX_BYTES", str(15 * 1024 * 1024)))
ALLOWED_MIME = {"audio/ogg", "audio/opus", "audio/mpeg", "audio/mp4", "audio/aac", "audio/wav", "audio/x-wav", "audio/webm", "application/octet-stream"}


class Engine(Protocol):
    def transcribe(self, path: str) -> str: ...


class WhisperEngine:
    """faster-whisper on CPU; the model is loaded once, lazily."""

    def __init__(self, model: str, compute_type: str, download_root: str | None = None) -> None:
        self._model_name = model
        self._compute_type = compute_type
        self._download_root = download_root
        self._model: object | None = None
        self._lock = threading.Lock()

    def _load(self) -> object:
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                # In compose the model is fetched once by `transcriber-model` and then loaded offline.
                self._model = WhisperModel(self._model_name, device="cpu", compute_type=self._compute_type, download_root=self._download_root)
            return self._model

    def transcribe(self, path: str) -> str:
        model = self._load()
        segments, _info = model.transcribe(path, language="pt", vad_filter=True, beam_size=1)  # type: ignore[attr-defined]
        return " ".join(seg.text.strip() for seg in segments).strip()


_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = WhisperEngine(
            os.environ.get("WHISPER_MODEL", "small"),
            os.environ.get("WHISPER_COMPUTE_TYPE", "int8"),
            os.environ.get("WHISPER_DOWNLOAD_ROOT") or None,
        )
    return _engine


def require_token(authorization: str = Header("")) -> None:
    expected = os.environ.get("WA_SERVICE_TOKEN", "")
    if len(expected) < 24:
        raise HTTPException(503, "transcriber_not_configured")
    sent = authorization.removeprefix("Bearer ").strip()
    if not sent or not hmac.compare_digest(sent, expected):
        raise HTTPException(401, "unauthorized")


app = FastAPI(title="Junin Transcriber", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/transcribe", dependencies=[Depends(require_token)])
async def transcribe(file: UploadFile = File(...), engine: Engine = Depends(get_engine)) -> dict[str, str]:
    if (file.content_type or "application/octet-stream") not in ALLOWED_MIME:
        raise HTTPException(415, "unsupported_media")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "file_too_large")
    if not data:
        raise HTTPException(422, "empty_file")
    with tempfile.NamedTemporaryFile(suffix=".audio", delete=True) as tmp:
        tmp.write(data)
        tmp.flush()
        try:
            text = engine.transcribe(tmp.name)
        except Exception as exc:  # report a code, never the audio
            log.error("transcription_failed", extra={"error_type": type(exc).__name__})
            raise HTTPException(500, "transcription_failed") from exc
    return {"text": text}
