"""T19 — authorized audio: MIME sniffing, limits, opt-in, encrypted storage, transcription status."""

from __future__ import annotations

import json
import secrets
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from junin.config import get_settings
from junin.db import session_scope
from junin.models import Media, Message
from junin.modules.integrations import signature
from junin.security.crypto import decrypt
from tests.conftest import Api, allowed_contact, run_outbox, set_env
from tests.test_ingest import HMAC_KEY, SERVICE, envelope, signed

OGG = b"OggS" + b"\x00" * 200


@pytest.fixture
def transcriber() -> Iterator[tuple[str, dict[str, Any]]]:
    state: dict[str, Any] = {"status": 200, "calls": 0, "auth": None}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            state["calls"] += 1
            state["auth"] = self.headers.get("authorization")
            self.rfile.read(int(self.headers.get("content-length", "0")))
            body = json.dumps({"text": "Cadê o pagamento da parcela A?"}).encode()
            self.send_response(state["status"])
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: Any) -> None:
            return

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", state
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def conn(owner: Api, monkeypatch: pytest.MonkeyPatch) -> str:
    set_env(monkeypatch, WA_MODE="web", WA_AUDIO_ENABLED="true")
    owner.ok("post", "/integrations/whatsapp/start", json={"confirm_terms": True})
    c = allowed_contact(owner)
    owner.ok("post", f"/contacts/{c['id']}/allow", json={"confirm": True, "audio_opt_in": True})
    from junin.models import Connection

    with session_scope() as db:
        return str(db.scalars(select(Connection.id)).one())


def upload(client: Any, conn_id: str, ext: str, data: bytes, duration: int | None = 30, *, key: str = HMAC_KEY) -> Any:
    ts = str(int(time.time()))
    nonce = secrets.token_hex(16)
    digest = f"{conn_id}|{ext}|{duration or ''}|".encode() + data
    headers = {"X-Junin-Service-Token": SERVICE, "X-Junin-Timestamp": ts, "X-Junin-Nonce": nonce, "X-Junin-Signature": signature(key, ts, nonce, "POST", "/internal/ingest/media", digest)}
    form = {"connection_id": conn_id, "external_id": ext}
    if duration is not None:
        form["duration_s"] = str(duration)
    return client.post("/internal/ingest/media", data=form, files={"file": ("a.ogg", data, "audio/ogg")}, headers=headers)


def audio_message(owner: Api, conn_id: str, ext: str, **over: Any) -> Any:
    env = envelope(ext=ext, source="whatsapp_web", connection_id=conn_id, kind="audio", body=None, **over)
    return signed(owner.client, "POST", "/internal/ingest/messages", {"envelopes": [env]}).json()["results"][0]


def test_audio_is_stored_encrypted_and_transcribed(owner: Api, conn: str, transcriber: tuple[str, dict[str, Any]], monkeypatch: pytest.MonkeyPatch) -> None:
    url, state = transcriber
    set_env(monkeypatch, TRANSCRIBER_URL=url)
    assert audio_message(owner, conn, "aud-1")["status"] == "created"
    r = upload(owner.client, conn, "aud-1", OGG)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "pending"
    with session_scope() as db:
        m = db.scalars(select(Media)).one()
        raw = (Path(get_settings().media_dir) / (m.object_key or "")).read_bytes()
        assert m.mime == "audio/ogg" and raw != OGG and b"OggS" not in raw
    run_outbox()
    assert state["calls"] == 1 and state["auth"] == f"Bearer {SERVICE}"
    with session_scope() as db:
        m = db.scalars(select(Media)).one()
        assert m.transcription_status == "processed" and m.retention_at is not None
        msg = db.scalars(select(Message)).one()
        assert (decrypt(msg.body_enc, f"{msg.workspace_id}:message") or "").startswith("[transcrição de áudio]")


def test_audio_rejections(owner: Api, conn: str) -> None:
    audio_message(owner, conn, "aud-2")
    assert upload(owner.client, conn, "aud-2", b"isto nao e audio").json()["code"] == "unsupported_media"
    assert upload(owner.client, conn, "aud-2", OGG, duration=99999).json()["code"] == "duration_limit"
    assert upload(owner.client, conn, "aud-2", OGG, key="chave-errada-chave-errada-chave-errada").status_code == 401
    assert upload(owner.client, conn, "nao-existe", OGG).status_code == 404
    # group audio never becomes a message, so its media has nowhere to go
    assert audio_message(owner, conn, "aud-grp", chat_kind="group")["code"] == "not_direct_chat"
    assert upload(owner.client, conn, "aud-grp", OGG).status_code == 404


def test_audio_requires_contact_opt_in(owner: Api, conn: str) -> None:
    c = owner.ok("get", "/contacts")["items"][0]
    owner.ok("post", f"/contacts/{c['id']}/allow", json={"confirm": True, "audio_opt_in": False})
    audio_message(owner, conn, "aud-3")
    r = upload(owner.client, conn, "aud-3", OGG)
    assert r.status_code == 403 and r.json()["code"] == "audio_not_allowed"


def test_missing_transcriber_reports_disabled_status(owner: Api, conn: str) -> None:
    audio_message(owner, conn, "aud-4")
    r = upload(owner.client, conn, "aud-4", OGG)
    assert r.json()["status"] == "disabled"
    assert owner.ok("get", "/integrations")["transcriber"]["configured"] is False


def test_transcriber_failure_then_manual_retry(owner: Api, conn: str, transcriber: tuple[str, dict[str, Any]], monkeypatch: pytest.MonkeyPatch) -> None:
    url, state = transcriber
    set_env(monkeypatch, TRANSCRIBER_URL=url)
    state["status"] = 500
    audio_message(owner, conn, "aud-5")
    media_id = upload(owner.client, conn, "aud-5", OGG).json()["media_id"]
    run_outbox()
    with session_scope() as db:
        m = db.scalars(select(Media)).one()
        assert (m.transcription_status, m.transcription_error) == ("failed", "http_500")
    state["status"] = 200
    owner.ok("post", f"/media/{media_id}/retranscribe")
    run_outbox()
    with session_scope() as db:
        assert db.scalars(select(Media)).one().transcription_status == "processed"
