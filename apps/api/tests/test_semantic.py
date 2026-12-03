"""R19 — semantic search: encrypted index, hybrid ranking, consent/deletion and degradation (ADR-008)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, text

from junin.config import ConfigError, get_settings
from junin.db import new_session, session_scope
from junin.intelligence.text import normalize
from junin.models import Embedding, Message, UsageDaily
from junin.services import semantic
from junin.services.ingest import ingest_envelope
from tests.conftest import Api, allowed_contact, set_env
from tests.test_ingest import envelope

TOKEN = "test-wa-service-token-0123456789abcdefghijkl"
# Concept axes of a tiny fake model: words of the same meaning share an axis and
# no word is shared between query and document, so only "meaning" can match.
CONCEPTS = [
    {"boleto", "fatura", "pagar", "quitar", "pagamento", "conta"},
    {"reuniao", "encontro", "call", "conversa"},
    {"viagem", "voo", "hotel", "passagem"},
]


def fake_vector(text: str) -> list[float]:
    words = set(normalize(text).replace("?", " ").replace(".", " ").split())
    v = [float(len(words & c)) for c in CONCEPTS] + [0.05]
    return v


class FakeServer:
    def __init__(self) -> None:
        self.inputs: list[list[str]] = []
        self.fail: str | None = None
        self.model = "modelo-local-ficticio"

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        if self.fail == "down":
            raise httpx.ConnectError("down")
        if self.fail == "500":
            return httpx.Response(500, json={"detail": "embedding_failed"})
        body = json.loads(request.content)
        self.inputs.append(body["input"])
        data = [{"index": i, "embedding": fake_vector(t)} for i, t in enumerate(body["input"])]
        return httpx.Response(200, json={"data": data, "model": self.model, "usage": {"prompt_tokens": 7 * len(data)}})


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> FakeServer:
    set_env(
        monkeypatch,
        EMBEDDINGS_MODE="local",
        EMBEDDINGS_URL="http://embedder:8020/v1",
        EMBEDDINGS_MODEL="modelo-local-ficticio",
        WA_SERVICE_TOKEN=TOKEN,
    )
    srv = FakeServer()
    semantic.set_embedder_override(semantic.Embedder(transport=httpx.MockTransport(srv.handler)))
    return srv


@pytest.fixture
def ws(owner: Api) -> uuid.UUID:
    assert owner.workspace_id
    return owner.workspace_id


def index() -> dict[str, int]:
    db = new_session()
    try:
        return semantic.run_indexer(db)
    finally:
        db.close()


def say(ws: uuid.UUID, body: str) -> None:
    with session_scope() as db:
        ingest_envelope(db, ws, envelope(body=body))
    with session_scope() as db:
        assert (db.scalar(select(func.count()).select_from(Message)) or 0) >= 1


def search(owner: Api, q: str, **params: Any) -> dict[str, Any]:
    return owner.ok("get", "/search", params={"q": q, **params})  # type: ignore[no-any-return]


def count(where: Callable[[Any], Any] | None = None) -> int:
    with session_scope() as db:
        stmt = select(func.count()).select_from(Embedding)
        if where is not None:
            stmt = stmt.where(where(Embedding))
        return int(db.scalar(stmt) or 0)


def test_disabled_by_default_is_text_only_and_reports_status(owner: Api) -> None:
    owner.ok("post", "/notes", 201, json={"title": "Quitar a fatura", "body": "cartão"})
    res = search(owner, "pagar boleto")
    assert res["semantic"] is False and res["semantic_status"] == "disabled" and res["items"] == []
    assert owner.ok("get", "/integrations")["semantic_search"]["mode"] == "disabled"
    assert index() == {"removed": 0}


def test_meaning_match_without_shared_words(owner: Api, server: FakeServer) -> None:
    note = owner.ok("post", "/notes", 201, json={"title": "Quitar a fatura do cartão", "body": "até sexta"})
    owner.ok("post", "/tasks", 201, json={"title": "Reservar hotel e passagem"})
    assert index()["embedded"] == 2
    res = search(owner, "pagar boleto")
    assert res["semantic"] is True and res["semantic_status"] == "active"
    assert [(i["type"], i["id"], i["match"]) for i in res["items"]] == [("note", note["id"], "semantic")]
    status = owner.ok("get", "/integrations")["semantic_search"]
    assert status == {"mode": "local", "model": "modelo-local-ficticio", "external": False, "indexed": 2, "detail": None}


def test_text_and_meaning_are_fused(owner: Api, server: FakeServer) -> None:
    both = owner.ok("post", "/notes", 201, json={"title": "Pagar boleto da escola", "body": "fevereiro"})
    meaning = owner.ok("post", "/notes", 201, json={"title": "Quitar fatura", "body": "luz"})
    index()
    items = search(owner, "pagar boleto")["items"]
    assert [i["id"] for i in items] == [both["id"], meaning["id"]]
    assert [i["match"] for i in items] == ["both", "semantic"]


def test_vectors_are_encrypted_and_reindexed_on_change(owner: Api, server: FakeServer) -> None:
    note = owner.ok("post", "/notes", 201, json={"title": "Encontro com fornecedor", "body": "pauta secreta fictícia"})
    index()
    with session_scope() as db:
        row = db.scalars(select(Embedding)).one()
        assert b"secreta" not in row.vector_enc and row.dim == 4
        first_hash = row.content_hash
    assert index()["embedded"] == 0  # unchanged content is not re-sent
    owner.ok("patch", f"/notes/{note['id']}", json={"version": note["version"], "body": "nova pauta"})
    assert index()["embedded"] == 1
    with session_scope() as db:
        assert db.scalars(select(Embedding)).one().content_hash != first_hash
    assert server.inputs[-1] == ["Encontro com fornecedor\nnova pauta"]


def test_only_allowed_contacts_messages_are_indexed(owner: Api, ws: uuid.UUID, server: FakeServer) -> None:
    contact = allowed_contact(owner)
    say(ws, "Consegue quitar a fatura hoje?")
    index()
    assert count(lambda e: e.source_type == "message") == 1
    hit = search(owner, "pagar boleto", types="messages")["items"]
    assert len(hit) == 1 and hit[0]["type"] == "message" and hit[0]["contact_id"] == contact["id"]
    # Revoking consent removes the vectors at once, before any indexing pass.
    owner.ok("post", f"/contacts/{contact['id']}/revoke")
    assert count(lambda e: e.source_type == "message") == 0
    assert search(owner, "pagar boleto", types="messages")["items"] == []
    index()
    assert count(lambda e: e.source_type == "message") == 0
    assert all("Consegue" not in t for batch in server.inputs[1:] for t in batch)


def test_trash_and_deletion_remove_vectors(owner: Api, server: FakeServer) -> None:
    keep = owner.ok("post", "/notes", 201, json={"title": "Quitar fatura", "body": "luz"})
    trash = owner.ok("post", "/notes", 201, json={"title": "Pagar conta", "body": "água"})
    task = owner.ok("post", "/tasks", 201, json={"title": "Pagar boleto"})
    index()
    assert count() == 3
    owner.ok("delete", f"/notes/{trash['id']}", 204)
    assert [i["id"] for i in search(owner, "quitar", types="notes")["items"]] == [keep["id"]]  # trashed note never surfaces
    assert index()["removed"] == 1
    owner.ok("delete", f"/tasks/{task['id']}", 204)
    assert count() == 1  # FK cascade with the source row


def test_engine_failure_keeps_text_search(owner: Api, server: FakeServer) -> None:
    note = owner.ok("post", "/notes", 201, json={"title": "Pagar boleto", "body": "x"})
    index()
    server.fail = "down"
    res = search(owner, "boleto")
    assert res["semantic_status"] == "unavailable" and res["semantic"] is False
    assert [i["id"] for i in res["items"]] == [note["id"]]
    owner.ok("post", "/notes", 201, json={"title": "Nova nota", "body": "y"})
    assert index()["errors"] == 1  # retried on the next pass; nothing is lost


def test_disabling_drops_existing_vectors(owner: Api, server: FakeServer, monkeypatch: pytest.MonkeyPatch) -> None:
    owner.ok("post", "/notes", 201, json={"title": "Pagar boleto", "body": "x"})
    index()
    assert count() == 1
    semantic.set_embedder_override(None)
    set_env(monkeypatch, EMBEDDINGS_MODE="disabled")
    assert index() == {"removed": 1}


def test_model_change_reindexes(owner: Api, server: FakeServer, monkeypatch: pytest.MonkeyPatch) -> None:
    owner.ok("post", "/notes", 201, json={"title": "Pagar boleto", "body": "x"})
    index()
    set_env(monkeypatch, EMBEDDINGS_MODEL="outro-modelo")
    semantic.set_embedder_override(semantic.Embedder(transport=httpx.MockTransport(server.handler)))
    assert index()["embedded"] == 1
    with session_scope() as db:
        assert db.scalars(select(Embedding.model)).one() == "outro-modelo"


def test_external_provider_counts_usage_and_respects_budget(owner: Api, ws: uuid.UUID, server: FakeServer, monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(
        monkeypatch,
        EMBEDDINGS_MODE="provider",
        EMBEDDINGS_URL="https://generativelanguage.googleapis.com/v1beta/openai",
        EMBEDDINGS_MODEL="modelo-local-ficticio",
        EMBEDDINGS_API_KEY=TOKEN,
        EMBEDDINGS_DIMENSIONS="768",
    )
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return server.handler(request)

    semantic.set_embedder_override(semantic.Embedder(transport=httpx.MockTransport(handler)))
    owner.ok("post", "/notes", 201, json={"title": "Pagar boleto", "body": "x"})
    index()
    assert sent[0]["dimensions"] == 768
    with session_scope() as db:
        assert db.scalars(select(UsageDaily.tokens_in)).one() == 7
    assert owner.ok("get", "/integrations")["semantic_search"]["external"] is True
    prefs = owner.ok("get", "/preferences")
    owner.ok("patch", "/preferences", json={"version": prefs["version"], "data": {"ai_daily_token_limit": 5}})
    calls = len(sent)
    assert search(owner, "quitar fatura")["semantic_status"] == "unavailable"
    owner.ok("post", "/notes", 201, json={"title": "Outra fatura", "body": "y"})
    index()
    assert len(sent) == calls  # over budget: nothing else leaves the server


def test_config_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, EMBEDDINGS_MODE="provider", EMBEDDINGS_URL="https://exemplo.invalid/v1", EMBEDDINGS_MODEL="m", EMBEDDINGS_API_KEY="k")
    with pytest.raises(ConfigError, match="EMBEDDINGS_ALLOWED_HOSTS"):
        get_settings().validate_for_boot()
    set_env(monkeypatch, EMBEDDINGS_URL="http://generativelanguage.googleapis.com/v1beta/openai")
    with pytest.raises(ConfigError, match="HTTPS"):
        get_settings().validate_for_boot()
    set_env(monkeypatch, EMBEDDINGS_MODE="local", EMBEDDINGS_URL="http://embedder:8020/v1", EMBEDDINGS_API_KEY=None, WA_SERVICE_TOKEN="")
    assert get_settings().embeddings_configured is False
    with pytest.raises(ConfigError, match="WA_SERVICE_TOKEN"):
        get_settings().validate_for_boot()


def test_only_hits_close_to_the_best_are_kept(owner: Api, server: FakeServer) -> None:
    best = owner.ok("post", "/notes", 201, json={"title": "Quitar fatura", "body": "luz"})
    owner.ok("post", "/notes", 201, json={"title": "Quitar fatura na reunião", "body": "encontro com o banco"})  # cosine ~0.7: off by more than MARGIN
    index()
    items = search(owner, "pagar boleto")["items"]
    assert [i["id"] for i in items] == [best["id"]]


def test_index_lock_is_released_with_a_busy_pool(owner: Api, server: FakeServer) -> None:
    """Regression: the unlock must run on the connection that holds the lock."""
    from junin.db import get_engine

    held = [get_engine().connect() for _ in range(3)]  # force several pooled connections
    for c in held:
        c.close()
    for _ in range(3):
        assert "embedded" in index()
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'")).scalar() == 0
