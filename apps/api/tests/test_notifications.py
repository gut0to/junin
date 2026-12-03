"""T10/T18/T21 — scheduler (reminders, briefings, pre-meeting), webhook and Web Push.

Webhook and Web Push are exercised against real local HTTP servers (no
mocks of the HTTP clients): the push payload is even decrypted with the
fake browser keys to prove it is encrypted and generic.
"""

from __future__ import annotations

import base64
import json
import os
import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import func, select, update

from junin.db import new_session, session_scope
from junin.models import Delivery, Notification, PushSubscription, Reminder, ReminderOccurrence
from junin.security.vapid import generate
from junin.services.notifications import due_deliveries, process_delivery
from junin.timeutil import at_local, utcnow
from junin.worker import scheduler
from tests.conftest import Api, set_env


class Recorder:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.status = 201


@pytest.fixture
def http_server() -> Iterator[tuple[str, Recorder]]:
    rec = Recorder()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("content-length", "0"))
            rec.requests.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": self.rfile.read(length)})
            self.send_response(rec.status)
            self.send_header("x-request-id", "req-123")
            self.send_header("content-length", "0")
            self.end_headers()

        def log_message(self, *_: Any) -> None:
            return

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", rec
    srv.shutdown()
    srv.server_close()


def tick(now: datetime | None = None) -> dict[str, int]:
    db = new_session()
    try:
        return scheduler.tick(db, now)
    finally:
        db.close()


def drain_deliveries() -> list[str]:
    out: list[str] = []
    for _ in range(5):
        db = new_session()
        try:
            ids = due_deliveries(db)
            if not ids:
                break
            out += [process_delivery(db, i) for i in ids]
        finally:
            db.close()
    return out


def _quiet_off(api: Api) -> None:
    p = api.ok("get", "/preferences")
    api.ok("patch", "/preferences", json={"version": p["version"], "data": {"quiet_start": "00:00", "quiet_end": "00:00"}})


# ---------------------------------------------------------------- scheduler / reminders


def test_due_reminder_fires_once_even_with_concurrent_schedulers(owner: Api) -> None:
    _quiet_off(owner)
    r = owner.ok("post", "/reminders", 201, json={"subject": "Pagar boleto fictício", "schedule_at": (utcnow() + timedelta(minutes=1)).isoformat()})
    with session_scope() as db:
        db.execute(update(Reminder).values(schedule_at=utcnow() - timedelta(minutes=1), next_run_at=utcnow() - timedelta(minutes=1)))
    results: list[dict[str, int]] = []
    barrier = threading.Barrier(3)

    def run() -> None:
        barrier.wait()
        results.append(tick())

    threads = [threading.Thread(target=run) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    tick()  # a later restart/tick must not refire
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(ReminderOccurrence)) == 1
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind == "reminder")) == 1
    notes = owner.ok("get", "/notifications")
    items = notes["items"] if isinstance(notes, dict) else notes
    assert items[0]["title"].startswith("Lembrete: Pagar boleto")
    assert owner.ok("get", f"/reminders/{r['id']}")["status"] == "done"


def test_late_reminder_after_outage_is_flagged_and_recurring_collapses(owner: Api) -> None:
    owner.ok("post", "/reminders", 201, json={"subject": "Diário", "schedule_at": (utcnow() + timedelta(minutes=1)).isoformat(), "recurrence_rule": "FREQ=DAILY"})
    start = utcnow() - timedelta(days=3, hours=2)
    with session_scope() as db:
        db.execute(update(Reminder).values(schedule_at=start, next_run_at=start))
    tick()
    with session_scope() as db:
        occ = db.scalars(select(ReminderOccurrence)).all()
        assert len(occ) == 1 and occ[0].late  # outage collapsed into the latest missed slot
        r = db.scalars(select(Reminder)).one()
        assert r.status == "active" and r.next_run_at and r.next_run_at > utcnow()


def test_quiet_hours_defer_push_but_not_inbox(owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    pub, priv = generate()
    set_env(monkeypatch, WEB_PUSH_ENABLED="true", VAPID_PUBLIC_KEY=pub, VAPID_PRIVATE_KEY=priv, VAPID_SUBJECT="mailto:teste@example.com")
    owner.ok("post", "/push/subscriptions", 201, json=_fake_subscription("http://127.0.0.1:9/push"))
    p = owner.ok("get", "/preferences")
    owner.ok("patch", "/preferences", json={"version": p["version"], "data": {"quiet_start": "00:00", "quiet_end": "23:59"}})
    owner.ok("post", "/reminders", 201, json={"subject": "Silencioso", "schedule_at": (utcnow() + timedelta(minutes=1)).isoformat()})
    with session_scope() as db:
        db.execute(update(Reminder).values(next_run_at=utcnow() - timedelta(seconds=5)))
    tick()
    with session_scope() as db:
        push = db.scalars(select(Delivery).where(Delivery.channel == "web_push")).one()
        assert push.next_retry_at and push.next_retry_at > utcnow()
        assert db.scalars(select(Delivery).where(Delivery.channel == "in_app")).one().status == "accepted"


def test_briefing_generated_once_at_configured_time(owner: Api) -> None:
    owner.ok("post", "/tasks", 201, json={"title": "Tarefa do dia", "due_date": datetime.now(UTC).date().isoformat()})
    day = utcnow().astimezone(__import__("zoneinfo").ZoneInfo("America/Sao_Paulo")).date()
    at = at_local(day, "07:30", "America/Sao_Paulo") + timedelta(minutes=5)
    assert tick(at)["briefings"] == 1
    assert tick(at + timedelta(minutes=10))["briefings"] == 0
    with session_scope() as db:
        n = db.scalars(select(Notification).where(Notification.kind == "briefing")).one()
        assert n.title == "Resumo da manhã"


def test_premeeting_notification(owner: Api) -> None:
    start = (utcnow() + timedelta(minutes=20)).replace(second=0, microsecond=0)
    owner.ok("post", "/events", 201, json={"title": "Reunião próxima", "start_at": start.isoformat(), "end_at": (start + timedelta(hours=1)).isoformat()})
    assert tick()["premeeting"] == 1
    assert tick()["premeeting"] == 0


# ---------------------------------------------------------------- Grok webhook (T18)


def _alert_notification(ws: uuid.UUID) -> uuid.UUID:
    from junin.services.notifications import notify

    with session_scope() as db:
        n = notify(db, ws, f"alert:{uuid.uuid4()}:1", "alert", "Cobrança: parcela A", "Corpo sensível fictício", "high", "alert", uuid.uuid4(), "/inbox")
        assert n is not None
        return n.id


@pytest.mark.parametrize(
    ("status", "expected", "code"),
    [(202, "accepted", None), (401, "failed", "config_401"), (429, "pending", "http_429"), (500, "pending", "http_500"), (302, "failed", "redirect_refused")],
)
def test_grok_webhook_states(owner: Api, monkeypatch: pytest.MonkeyPatch, http_server: tuple[str, Recorder], status: int, expected: str, code: str | None) -> None:
    url, rec = http_server
    rec.status = status
    set_env(monkeypatch, GROK_WEBHOOK_ENABLED="true", GROK_WEBHOOK_URL=f"{url}/hook", GROK_WEBHOOK_TOKEN="routine-token-fake", GROK_WEBHOOK_ALLOWED_HOSTS="127.0.0.1")
    _quiet_off(owner)  # deliveries must not depend on the wall-clock hour
    assert owner.workspace_id
    nid = _alert_notification(owner.workspace_id)
    drain_deliveries()
    with session_scope() as db:
        d = db.scalars(select(Delivery).where(Delivery.notification_id == nid, Delivery.channel == "grok")).one()
        assert d.status == expected and d.last_error_code == code
        # in-app fallback always exists
        assert db.scalars(select(Delivery).where(Delivery.notification_id == nid, Delivery.channel == "in_app")).one().status == "accepted"
    body = json.loads(rec.requests[0]["body"])
    assert set(body) == {"event_id", "alert_id", "priority", "occurred_at"}
    assert "sensível" not in rec.requests[0]["body"].decode() and "parcela" not in rec.requests[0]["body"].decode()
    assert rec.requests[0]["headers"]["authorization"] == "Bearer routine-token-fake"


def test_grok_webhook_refuses_host_outside_allowlist(owner: Api, monkeypatch: pytest.MonkeyPatch, http_server: tuple[str, Recorder]) -> None:
    url, rec = http_server
    set_env(monkeypatch, GROK_WEBHOOK_ENABLED="true", GROK_WEBHOOK_URL=f"{url}/hook", GROK_WEBHOOK_TOKEN="t", GROK_WEBHOOK_ALLOWED_HOSTS="api.x.ai")
    _quiet_off(owner)  # deliveries must not depend on the wall-clock hour
    assert owner.workspace_id
    nid = _alert_notification(owner.workspace_id)
    drain_deliveries()
    with session_scope() as db:
        d = db.scalars(select(Delivery).where(Delivery.notification_id == nid, Delivery.channel == "grok")).one()
        assert (d.status, d.last_error_code) == ("failed", "host_not_allowed")
    assert rec.requests == []


# ---------------------------------------------------------------- Web Push (T21)


_CLIENT_KEY = ec.generate_private_key(ec.SECP256R1())
_AUTH = os.urandom(16)


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _fake_subscription(endpoint: str) -> dict[str, Any]:
    pub = _CLIENT_KEY.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return {"endpoint": endpoint, "keys": {"p256dh": _b64(pub), "auth": _b64(_AUTH)}}


def test_web_push_encrypted_generic_payload_and_expired_subscription(owner: Api, monkeypatch: pytest.MonkeyPatch, http_server: tuple[str, Recorder]) -> None:
    import http_ece

    url, rec = http_server
    pub, priv = generate()
    set_env(monkeypatch, WEB_PUSH_ENABLED="true", VAPID_PUBLIC_KEY=pub, VAPID_PRIVATE_KEY=priv, VAPID_SUBJECT="mailto:teste@example.com")
    assert owner.ok("get", "/push/config")["vapid_public_key"] == pub
    _quiet_off(owner)
    owner.ok("post", "/push/subscriptions", 201, json=_fake_subscription(f"{url}/push/abc"))
    res = owner.ok("post", "/push/test")
    assert res["push_deliveries"] == 1
    assert drain_deliveries() == ["accepted"]
    req = rec.requests[0]
    assert req["headers"]["content-encoding"] == "aes128gcm" and req["headers"]["authorization"].startswith("vapid ")
    plain = json.loads(http_ece.decrypt(req["body"], private_key=_CLIENT_KEY, auth_secret=_AUTH, version="aes128gcm"))
    assert plain["title"] == "Junin" and "Teste de notificação" not in json.dumps(plain)
    # Expired subscription (410) is revoked and skipped
    rec.status = 410
    owner.ok("post", "/push/test")
    assert drain_deliveries() == ["skipped"]
    with session_scope() as db:
        assert db.scalars(select(PushSubscription)).one().revoked_at is not None


def test_push_disabled_keeps_inbox_working(owner: Api) -> None:
    assert owner.ok("get", "/push/config")["enabled"] is False
    assert owner.post("/push/test").status_code == 503
    assert owner.workspace_id
    _alert_notification(owner.workspace_id)
    notes = owner.ok("get", "/notifications")
    items = notes["items"] if isinstance(notes, dict) else notes
    assert len(items) == 1
    owner.ok("post", "/notifications/read-all", 204)
    notes = owner.ok("get", "/notifications?unread_only=true")
    assert (notes["items"] if isinstance(notes, dict) else notes) == []
