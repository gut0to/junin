"""T12/T16/T20 — search scope, export, contact/workspace deletion, tombstones, backup crypto."""

from __future__ import annotations

import io
import json
import os
import shutil
import uuid
from pathlib import Path

import pytest
from sqlalchemy import func, select

from junin import backup
from junin.db import session_scope
from junin.models import AuditEvent, Contact, Evidence, Message, Obligation, Task
from tests.conftest import Api, allowed_contact, analyze_pending
from tests.test_intelligence import say


@pytest.fixture
def ws(owner: Api) -> uuid.UUID:
    allowed_contact(owner)
    assert owner.workspace_id
    return owner.workspace_id


def test_search_across_types_without_embeddings(owner: Api, ws: uuid.UUID) -> None:
    owner.ok("post", "/tasks", 201, json={"title": "Revisar orçamento Aurora"})
    owner.ok("post", "/notes", 201, json={"title": "Reunião", "body": "Discutir orçamento com cliente", "tags": ["aurora"]})
    say(ws, "Segue o orçamento atualizado da Aurora.")
    res = owner.ok("get", "/search?q=orçamento")
    types = {h["type"] for h in res["items"]}
    assert {"task", "note", "message"} <= types
    assert res["semantic"] is False
    assert {h["type"] for h in owner.ok("get", "/search?q=aurora&types=notes")["items"]} == {"note"}
    assert owner.get("/search?q=a").status_code == 422


def test_revoked_contact_messages_leave_search(owner: Api, ws: uuid.UUID) -> None:
    say(ws, "Código fictício XPTO-42 do pedido.")
    assert any(h["type"] == "message" for h in owner.ok("get", "/search?q=XPTO-42")["items"])
    c = owner.ok("get", "/contacts")["items"][0]
    owner.ok("post", f"/contacts/{c['id']}/revoke")
    assert owner.ok("get", "/search?q=XPTO-42")["items"] == []
    assert owner.get(f"/contacts/{c['id']}/messages").status_code in (403, 404)


def test_export_contains_decrypted_owned_data_only(owner: Api, other: Api, ws: uuid.UUID) -> None:
    owner.ok("post", "/tasks", 201, json={"title": "Minha tarefa"})
    other.ok("post", "/tasks", 201, json={"title": "Tarefa do outro"})
    say(ws, "Mensagem fictícia exportável.")
    r = owner.get("/privacy/export")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert [t["title"] for t in data["tasks"]] == ["Minha tarefa"]
    assert data["messages"][0]["body"] == "Mensagem fictícia exportável."
    assert "password_hash" not in r.text and "token_hash" not in r.text and "external_ref_enc" not in r.text


def test_delete_contact_removes_derived_data_and_writes_tombstone(owner: Api, ws: uuid.UUID) -> None:
    say(ws, "Cadê o pagamento da parcela A? Código ZZ-99.")
    analyze_pending()
    c = owner.ok("get", "/contacts")["items"][0]
    assert owner.post("/privacy/delete", json={"scope": "contact", "contact_id": c["id"], "confirm_text": "nao"}).status_code == 422
    owner.ok("post", "/privacy/delete", json={"scope": "contact", "contact_id": c["id"], "confirm_text": "EXCLUIR"})
    with session_scope() as db:
        for model in (Contact, Message, Obligation, Evidence):
            assert db.scalar(select(func.count()).select_from(model)) == 0, model.__name__
        # audit keeps metadata only, never message content
        for a in db.scalars(select(AuditEvent)):
            assert "ZZ-99" not in json.dumps(a.meta or {})
    tomb = Path(os.environ["TOMBSTONE_FILE"]).read_text(encoding="utf-8").strip().splitlines()
    rec = json.loads(tomb[-1])
    assert rec["kind"] == "contact" and rec["contact_id"] == c["id"] and "ZZ-99" not in tomb[-1]
    assert owner.ok("get", "/search?q=ZZ-99")["items"] == []


def test_delete_all_content_keeps_login(owner: Api, ws: uuid.UUID) -> None:
    owner.ok("post", "/tasks", 201, json={"title": "Some"})
    say(ws, "Mensagem a apagar.")
    owner.ok("post", "/privacy/delete", json={"scope": "all_content", "confirm_text": "EXCLUIR"})
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Task)) == 0
        assert db.scalar(select(func.count()).select_from(Message)) == 0
    assert owner.get("/auth/me").status_code == 200


def test_backup_stream_encryption_detects_tampering_and_truncation() -> None:
    key = os.urandom(32)
    plain = os.urandom(backup.CHUNK * 2 + 123)
    enc = io.BytesIO()
    backup.encrypt_stream(io.BytesIO(plain), enc, key)  # type: ignore[arg-type]
    blob = enc.getvalue()
    out = io.BytesIO()
    backup.decrypt_stream(io.BytesIO(blob), out, key)  # type: ignore[arg-type]
    assert out.getvalue() == plain
    tampered = bytearray(blob)
    tampered[len(backup.MAGIC) + 40] ^= 1
    with pytest.raises(Exception):  # noqa: B017 - GCM authentication failure
        backup.decrypt_stream(io.BytesIO(bytes(tampered)), io.BytesIO(), key)  # type: ignore[arg-type]
    first_chunk = len(backup.MAGIC) + 4 + 12 + backup.CHUNK + 16
    with pytest.raises(Exception):  # noqa: B017 - truncated after a non-final chunk
        backup.decrypt_stream(io.BytesIO(blob[:first_chunk]), io.BytesIO(), key)  # type: ignore[arg-type]
    with pytest.raises(Exception):  # noqa: B017 - wrong key
        backup.decrypt_stream(io.BytesIO(blob), io.BytesIO(), os.urandom(32))  # type: ignore[arg-type]


def test_tombstones_reapplied_after_restore(owner: Api, ws: uuid.UUID) -> None:
    from junin.config import get_settings
    from junin.services.privacy import write_tombstone

    c = owner.ok("get", "/contacts")["items"][0]
    say(ws, "Mensagem antiga.")
    # Simulate: backup contained the contact; later it was deleted (tombstone); restore brought it back.
    write_tombstone({"kind": "contact", "workspace_id": str(ws), "contact_id": c["id"], "external_ref_hash": None})
    assert backup.apply_tombstones(get_settings().database_url) == 1
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Message)) == 0


@pytest.mark.skipif(shutil.which("pg_dump") is None or shutil.which("pg_restore") is None, reason="pg_dump/pg_restore ausentes neste host; executado no container da API e no CI")
def test_full_backup_and_restore_roundtrip(owner: Api, ws: uuid.UUID, tmp_path: Path) -> None:
    from junin.config import get_settings

    owner.ok("post", "/tasks", 201, json={"title": "Antes do backup"})
    say(ws, "Mensagem no backup.")
    info = json.loads(backup.backup(str(tmp_path)))
    assert info["counts"]["tasks"] == 1 and Path(info["backup"]).read_bytes()[:5] == backup.MAGIC
    assert b"Antes do backup" not in Path(info["backup"]).read_bytes()
    owner.ok("post", "/tasks", 201, json={"title": "Depois do backup"})
    c = owner.ok("get", "/contacts")["items"][0]
    owner.ok("post", "/privacy/delete", json={"scope": "contact", "contact_id": c["id"], "confirm_text": "EXCLUIR"})
    result = json.loads(backup.restore(info["backup"], get_settings().database_url))
    assert result["counts"]["tasks"] == 1  # state of the backup
    assert result["counts"]["messages"] == 0 and result["tombstones_applied"] >= 1  # deletion honoured
