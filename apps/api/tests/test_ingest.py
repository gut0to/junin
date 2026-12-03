"""T02/T03/T04 — filtered ingestion, dedupe, outbox resilience and collector auth."""

from __future__ import annotations

import json
import secrets
import threading
import time
import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, update

from junin.db import new_session, session_scope
from junin.models import Alert, AnalysisWindow, Connection, Message, Outbox
from junin.services import outbox
from junin.services.ingest import ingest_envelope
from junin.timeutil import utcnow
from tests.conftest import Api, allowed_contact, analyze_pending, run_outbox, set_env

SERVICE = "test-wa-service-token-0123456789abcdefghijkl"
HMAC_KEY = "test-wa-hmac-key-0123456789abcdefghijklmnopqrs"


def envelope(ref: str = "5500000000001@c.us", ext: str | None = None, **over: Any) -> dict[str, Any]:
    env = {
        "schema_version": "1.0",
        "source": "authorized_import",
        "connection_id": "manual",
        "external_id": ext or f"ext-{uuid.uuid4()}",
        "contact_external_ref": ref,
        "chat_kind": "direct",
        "direction": "incoming",
        "occurred_at": (utcnow() - timedelta(minutes=1)).isoformat(),
        "kind": "text",
        "body": "Cadê o pagamento da parcela A? Preciso até amanhã.",
    }
    env.update(over)
    return env


def signed(client: Any, method: str, path: str, payload: dict[str, Any] | None = None, *, key: str = HMAC_KEY, token: str = SERVICE, nonce: str | None = None, ts: int | None = None) -> Any:
    from junin.modules.integrations import signature

    body = json.dumps(payload).encode() if payload is not None else b""
    ts_s = str(ts if ts is not None else int(time.time()))
    nonce = nonce or secrets.token_hex(16)
    headers = {
        "X-Junin-Service-Token": token,
        "X-Junin-Timestamp": ts_s,
        "X-Junin-Nonce": nonce,
        "X-Junin-Signature": signature(key, ts_s, nonce, method, path, body),
        "Content-Type": "application/json",
    }
    return client.request(method, path, content=body, headers=headers)


def ingest(ws: uuid.UUID, env: dict[str, Any]) -> Any:
    with session_scope() as db:
        return ingest_envelope(db, ws, env)


@pytest.mark.parametrize(
    ("over", "code"),
    [
        ({"chat_kind": "group"}, "not_direct_chat"),
        ({"chat_kind": "status"}, "not_direct_chat"),
        ({"chat_kind": "channel"}, "not_direct_chat"),
        ({"contact_external_ref": "5599999999999@c.us"}, "contact_not_allowed"),
        ({"source": "fixture"}, "fixture_disabled"),
        ({"occurred_at": (utcnow() + timedelta(hours=2)).isoformat()}, "timestamp_in_future"),
        ({"schema_version": "2.0"}, "invalid_schema_version"),
    ],
)
def test_rejected_envelopes_never_persist(owner: Api, over: dict[str, Any], code: str) -> None:
    allowed_contact(owner)
    assert owner.workspace_id
    res = ingest(owner.workspace_id, envelope(**over))
    assert (res.status, res.code) == ("rejected", code)
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Message)) == 0
        assert db.scalar(select(func.count()).select_from(Outbox)) == 0


def test_blocked_and_revoked_contacts_are_filtered(owner: Api) -> None:
    c = allowed_contact(owner)
    assert owner.workspace_id
    owner.ok("post", f"/contacts/{c['id']}/revoke")
    assert ingest(owner.workspace_id, envelope()).code == "contact_not_allowed"
    owner.ok("post", f"/contacts/{c['id']}/allow", json={"confirm": True})
    owner.ok("post", f"/contacts/{c['id']}/block")
    assert ingest(owner.workspace_id, envelope()).code == "contact_not_allowed"


def test_allow_requires_explicit_confirmation(owner: Api) -> None:
    c = owner.ok("post", "/contacts", 201, json={"display_name": "Sem confirmação", "phone": "5500000000009"})
    r = owner.post(f"/contacts/{c['id']}/allow", json={"confirm": False})
    assert r.status_code == 422


def test_incoming_and_outgoing_direct_messages_are_stored_encrypted(owner: Api) -> None:
    allowed_contact(owner)
    assert owner.workspace_id
    assert ingest(owner.workspace_id, envelope()).status == "created"
    assert ingest(owner.workspace_id, envelope(direction="outgoing", body="Vou verificar.")).status == "created"
    with session_scope() as db:
        rows = db.scalars(select(Message)).all()
        assert len(rows) == 2
        assert all(r.body_enc and "pagamento" not in r.body_enc for r in rows)
        assert db.scalar(select(func.count()).select_from(Outbox).where(Outbox.type == "message.ingested")) == 2


def test_duplicate_external_id_is_idempotent(owner: Api) -> None:
    allowed_contact(owner)
    assert owner.workspace_id
    env = envelope(ext="dup-1")
    assert ingest(owner.workspace_id, env).status == "created"
    again = ingest(owner.workspace_id, env)
    assert again.status == "duplicate" and again.message_id is not None


def test_concurrent_duplicates_create_one_message(owner: Api) -> None:
    allowed_contact(owner)
    ws = owner.workspace_id
    assert ws
    env = envelope(ext="race-1")
    results: list[str] = []
    barrier = threading.Barrier(6)

    def worker() -> None:
        barrier.wait()
        with session_scope() as db:
            results.append(ingest_envelope(db, ws, dict(env)).status)

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("created") == 1
    assert results.count("duplicate") == 5
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Message)) == 1
        assert db.scalar(select(func.count()).select_from(Outbox)) == 1


def test_out_of_order_messages_share_window_and_order(owner: Api) -> None:
    allowed_contact(owner)
    ws = owner.workspace_id
    assert ws
    now = utcnow()
    ingest(ws, envelope(ext="b", occurred_at=(now - timedelta(minutes=1)).isoformat(), body="E a parcela A?"))
    ingest(ws, envelope(ext="a", occurred_at=(now - timedelta(minutes=3)).isoformat(), body="Cadê o pagamento da parcela A?"))
    run_outbox()
    with session_scope() as db:
        windows = db.scalars(select(AnalysisWindow)).all()
        assert len(windows) == 1
        assert windows[0].first_message_at < windows[0].last_message_at
    analyze_pending()
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Alert)) == 1


def test_broker_down_keeps_outbox_pending_then_recovers_without_duplicates(owner: Api) -> None:
    allowed_contact(owner)
    assert owner.workspace_id
    ingest(owner.workspace_id, envelope(ext="redis-down"))

    def broken(_: uuid.UUID) -> None:
        raise ConnectionError("redis down")

    db = new_session()
    try:
        assert outbox.dispatch(db, broken) == 0
        row = db.scalars(select(Outbox)).one()
        assert row.state == "pending"
    finally:
        db.close()
    # Recovery: published twice (at-least-once) but processed once.
    analyze_pending()
    db = new_session()
    try:
        row = db.scalars(select(Outbox).where(Outbox.type == "message.ingested")).one()
        assert row.state == "done"
        assert outbox.process(db, row.id) == "not_claimed"
    finally:
        db.close()
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Alert)) == 1


def test_expired_lease_is_reclaimed(owner: Api) -> None:
    allowed_contact(owner)
    assert owner.workspace_id
    ingest(owner.workspace_id, envelope(ext="lease"))
    with session_scope() as db:
        db.execute(update(Outbox).values(state="processing", lease_until=utcnow() - timedelta(minutes=5), attempts=1))
    db = new_session()
    try:
        assert outbox.reconcile(db) == 1
        assert db.scalars(select(Outbox)).one().state == "pending"
    finally:
        db.close()
    assert run_outbox() == 1


def test_failing_handler_backs_off_and_dead_letters(owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    from junin.worker import handlers

    allowed_contact(owner)
    assert owner.workspace_id
    ingest(owner.workspace_id, envelope(ext="boom"))

    def boom(*_: Any) -> None:
        raise RuntimeError("boom")

    monkeypatch.setitem(handlers.HANDLERS, "message.ingested", boom)
    db = new_session()
    try:
        oid = db.scalars(select(Outbox.id)).one()
        assert outbox.process(db, oid) == "pending"
        row = db.get(Outbox, oid)
        assert row is not None and row.next_retry_at > utcnow() and row.last_error_code == "RuntimeError"
        db.execute(update(Outbox).values(attempts=outbox.MAX_ATTEMPTS))
        db.commit()
        assert outbox.process(db, oid) == "dead"
    finally:
        db.close()


# ---------------------------------------------------------------- collector internal API


@pytest.fixture
def collector(owner: Api, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    set_env(monkeypatch, WA_MODE="web")
    status = owner.ok("post", "/integrations/whatsapp/start", json={"confirm_terms": True})
    with session_scope() as db:
        conn = db.scalars(select(Connection)).one()
        cid = str(conn.id)
    return {"connection_id": cid, "status": status}


def test_internal_routes_hidden_without_collector_credentials(owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, WA_SERVICE_TOKEN="", WA_HMAC_KEY="")
    r = signed(owner.client, "GET", "/internal/collector/config", key="", token="")
    assert r.status_code == 404


def test_collector_idles_while_whatsapp_is_off(owner: Api) -> None:
    r = signed(owner.client, "GET", "/internal/collector/config")
    assert r.status_code == 200
    assert r.json()["desired_state"] == "stopped" and r.json()["allowlist"] == []
    r = signed(owner.client, "POST", "/internal/ingest/messages", {"envelopes": [envelope(source="whatsapp_web")]})
    assert r.status_code == 409 and r.json()["code"] == "wa_disabled"


def test_collector_config_requires_valid_signature_and_rejects_replay(owner: Api, collector: dict[str, Any]) -> None:
    c = owner.client
    allowed_contact(owner)
    assert signed(c, "GET", "/internal/collector/config", token="wrong-token-wrong-token-wrong-token").status_code == 401
    assert signed(c, "GET", "/internal/collector/config", key="wrong-key-wrong-key-wrong-key-wrong").status_code == 401
    assert signed(c, "GET", "/internal/collector/config", ts=int(time.time()) - 3600).status_code == 401
    r = signed(c, "GET", "/internal/collector/config", nonce="n" * 20)
    assert r.status_code == 200
    body = r.json()
    assert body["connection_id"] == collector["connection_id"]
    assert body["allowlist"] == [{"ref": "5500000000001@c.us", "audio": False}]
    assert signed(c, "GET", "/internal/collector/config", nonce="n" * 20).status_code == 409


def test_collector_ingest_batch_filters_and_dedupes(owner: Api, collector: dict[str, Any]) -> None:
    allowed_contact(owner)
    cid = collector["connection_id"]
    envs = [
        envelope(ext="w1", source="whatsapp_web", connection_id=cid),
        envelope(ext="w1", source="whatsapp_web", connection_id=cid),
        envelope(ext="w2", source="whatsapp_web", connection_id=cid, chat_kind="group"),
        envelope(ext="w3", source="whatsapp_web", connection_id=cid, contact_external_ref="5599999999999@c.us"),
        envelope(ext="w4", source="whatsapp_web", connection_id=str(uuid.uuid4())),
    ]
    r = signed(owner.client, "POST", "/internal/ingest/messages", {"envelopes": envs})
    assert r.status_code == 200, r.text
    statuses = [(x["status"], x["code"]) for x in r.json()["results"]]
    assert statuses == [
        ("created", None),
        ("duplicate", None),
        ("rejected", "not_direct_chat"),
        ("rejected", "contact_not_allowed"),
        ("rejected", "connection_mismatch"),
    ]
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Message)) == 1


def test_ready_heartbeat_closes_a_gap_the_collector_forgot(owner: Api, collector: dict[str, Any]) -> None:
    cid = collector["connection_id"]
    signed(owner.client, "POST", "/internal/collector/heartbeat", {"connection_id": cid, "status": "degraded", "gap_started_at": "2026-01-05T12:00:00Z"})
    wa = owner.ok("get", "/integrations")["whatsapp"]
    assert wa["gap_started_at"] and wa["gap_ended_at"] is None
    # A degraded heartbeat without gap data leaves it open
    signed(owner.client, "POST", "/internal/collector/heartbeat", {"connection_id": cid, "status": "degraded"})
    assert owner.ok("get", "/integrations")["whatsapp"]["gap_ended_at"] is None
    # Restarted collector is ready and reports no gap: the open one ends
    signed(owner.client, "POST", "/internal/collector/heartbeat", {"connection_id": cid, "status": "ready"})
    assert owner.ok("get", "/integrations")["whatsapp"]["gap_ended_at"] is not None


def test_heartbeat_updates_status_and_logout_flow(owner: Api, collector: dict[str, Any]) -> None:
    cid = collector["connection_id"]
    r = signed(owner.client, "POST", "/internal/collector/heartbeat", {"connection_id": cid, "status": "ready", "adapter_version": "test"})
    assert r.status_code == 200 and r.json()["desired_state"] == "running"
    integ = owner.ok("get", "/integrations")
    assert integ["whatsapp"]["status"] == "ready"
    signed(owner.client, "POST", "/internal/collector/qr", {"connection_id": cid, "qr": "QR-FICTICIO"})
    assert owner.ok("get", "/integrations/whatsapp/qr")["qr"] == "QR-FICTICIO"
    owner.ok("post", "/integrations/whatsapp/logout")
    r = signed(owner.client, "POST", "/internal/collector/heartbeat", {"connection_id": cid, "status": "ready"})
    assert r.json()["desired_state"] == "logout"
    assert owner.get("/integrations/whatsapp/qr").status_code == 404
    # Unlinked: collector cannot ingest anymore
    r = signed(owner.client, "POST", "/internal/ingest/messages", {"envelopes": [envelope(source="whatsapp_web", connection_id=cid)]})
    assert r.status_code == 409
