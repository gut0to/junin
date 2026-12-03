"""Operational CLI, demo seed, workers, rate limiting and remaining REST surfaces."""

from __future__ import annotations

import io
import json
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from junin import cli
from junin.db import session_scope
from junin.models import Alert, AuthSession, JobRun, Outbox
from junin.timeutil import utcnow
from tests.conftest import PASSWORD, Api, allowed_contact, analyze_pending, make_owner, set_env
from tests.test_intelligence import say


class _Stdin(io.StringIO):
    def isatty(self) -> bool:
        return False


def run_cli(args: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], stdin: str = "") -> tuple[int, str, str]:
    monkeypatch.setattr("sys.stdin", _Stdin(stdin))
    code = cli.main(args)
    out = capsys.readouterr()
    return code, out.out, out.err


def test_cli_owner_lifecycle_and_seed(app: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(["has-owner"], monkeypatch, capsys)[0] == 3
    code, out, _ = run_cli(["create-owner", "--email", "cli@example.com", "--name", "CLI"], monkeypatch, capsys, PASSWORD + "\n")
    assert code == 0 and "Titular criado" in out
    assert run_cli(["has-owner"], monkeypatch, capsys)[0] == 0
    code, _, err = run_cli(["create-owner", "--email", "cli@example.com", "--name", "CLI"], monkeypatch, capsys, PASSWORD + "\n")
    assert code == 1 and "Já existe" in err
    code, _, err = run_cli(["seed-demo", "--email", "cli@example.com"], monkeypatch, capsys)
    assert code == 2 and "--yes" in err
    code, out, _ = run_cli(["seed-demo", "--email", "cli@example.com", "--yes"], monkeypatch, capsys)
    assert code == 0 and json.loads(out)["status"] == "seeded"
    code, out, _ = run_cli(["seed-demo", "--email", "cli@example.com", "--yes"], monkeypatch, capsys)
    assert json.loads(out)["status"] == "already_seeded"
    api = Api(app, "cli@example.com")
    api.login()
    assert len(api.ok("get", "/tasks?view=all")["items"]) == 4
    alerts = api.ok("get", "/alerts?state=all")["items"]
    assert alerts and all(a["engine"] == "rules" for a in alerts)
    code, out, _ = run_cli(["reset-password", "--email", "cli@example.com"], monkeypatch, capsys, "OutraSenhaForte789\n")
    assert code == 0
    assert api.get("/auth/me").status_code == 401  # sessions revoked
    Api(app, "cli@example.com").login("OutraSenhaForte789")


def test_cli_seed_refused_in_production(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    set_env(monkeypatch, APP_ENV="production")
    code, _, err = run_cli(["seed-demo", "--yes"], monkeypatch, capsys)
    assert code == 2 and "produção" in err


def test_cli_utilities(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run_cli(["gen-secrets"], monkeypatch, capsys)
    keys = dict(line.split("=", 1) for line in out.strip().splitlines())
    assert code == 0 and set(keys) >= {"SESSION_SECRET", "CSRF_SECRET", "DATA_ENCRYPTION_KEY", "BACKUP_ENCRYPTION_KEY"}
    assert len(keys["SESSION_SECRET"]) >= 32
    code, out, _ = run_cli(["gen-vapid"], monkeypatch, capsys)
    assert code == 0 and "VAPID_PUBLIC_KEY=" in out
    code, out, _ = run_cli(["check-config"], monkeypatch, capsys)
    assert code == 0 and "válida" in out
    set_env(monkeypatch, SESSION_SECRET="curto")
    code, _, err = run_cli(["check-config"], monkeypatch, capsys)
    assert code == 1 and "SESSION_SECRET" in err
    set_env(monkeypatch, SESSION_SECRET="test-session-secret-0123456789abcdefghijklmnop")
    code, out, _ = run_cli(["eval-rules", "tests/fixtures/classification_dataset.json"], monkeypatch, capsys)
    assert code == 0 and json.loads(out)["examples"] >= 60
    code, _, err = run_cli(["restore", "x.jbk"], monkeypatch, capsys)
    assert code == 2 and "--yes" in err


def test_celery_tasks_and_dispatcher_iteration(owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    from junin.worker import celery_app, dispatcher

    allowed_contact(owner)
    assert owner.workspace_id
    say(owner.workspace_id, "Cadê o pagamento?")
    with session_scope() as db:
        oid = db.scalars(select(Outbox.id)).one()
    assert celery_app.process_outbox(str(oid)) == "done"
    assert isinstance(celery_app.tick(), dict)
    published: list[Any] = []
    monkeypatch.setattr(celery_app, "publish_outbox", published.append)
    monkeypatch.setattr(celery_app, "publish_delivery", published.append)

    def stop(_: float) -> None:
        dispatcher._running = False

    monkeypatch.setattr("junin.worker.dispatcher.time.sleep", stop)
    monkeypatch.setattr("junin.worker.dispatcher.signal.signal", lambda *_: None)
    dispatcher._running = True
    dispatcher.run_forever(0)
    with session_scope() as db:
        assert db.get(JobRun, "dispatcher") is not None
        assert db.get(JobRun, "scheduler") is not None


def test_rate_limit_uses_redis_outside_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    from junin.security import ratelimit

    set_env(monkeypatch, APP_ENV="development")
    key = f"probe-{utcnow().timestamp()}"
    assert ratelimit.hit("unit", key, 2, 60)
    assert ratelimit.hit("unit", key, 2, 60)
    assert not ratelimit.hit("unit", key, 2, 60)


def test_login_rate_limited(app: Any) -> None:
    make_owner()
    api = Api(app, "titular@example.com")
    codes = [api.client.post("/api/v1/auth/login", json={"email": f"x{i}@example.com", "password": "Errada123456"}).status_code for i in range(12)]
    assert 429 in codes


def test_onboarding_preferences_and_audit(owner: Api) -> None:
    assert owner.post("/onboarding/complete", json={"timezone": "America/Sao_Paulo", "accept_privacy_terms": False}).status_code == 422
    assert owner.post("/onboarding/complete", json={"timezone": "Mars/Base", "accept_privacy_terms": True}).status_code == 422
    me = owner.ok("post", "/onboarding/complete", json={"timezone": "America/Manaus", "display_name": "Novo Nome", "accept_privacy_terms": True})
    assert me["onboarded"] and me["timezone"] == "America/Manaus" and me["display_name"] == "Novo Nome"
    p = owner.ok("get", "/preferences")
    assert p["timezone"] == "America/Manaus"
    owner.ok("patch", "/preferences", json={"version": p["version"], "data": {"quiet_start": "23:00"}})
    assert owner.patch("/preferences", json={"version": p["version"], "data": {"quiet_start": "21:00"}}).status_code == 409
    assert owner.patch("/preferences", json={"version": p["version"] + 1, "data": {"quiet_start": "25:99"}}).status_code == 422
    audit = owner.ok("get", "/audit?limit=5")
    items = audit["items"] if isinstance(audit, dict) else audit
    assert items and all("body" not in json.dumps(i) for i in items)
    assert owner.post("/auth/change-password", json={"current_password": "Errada123456", "new_password": "NovaSenhaForte456"}).status_code == 401


def test_contacts_full_cycle(owner: Api) -> None:
    c = allowed_contact(owner)
    assert owner.post("/contacts", json={"display_name": "Duplicado", "phone": "5500000000001"}).status_code == 409
    c = owner.ok("patch", f"/contacts/{c['id']}", json={"version": c["version"], "priority": 8, "notes": "Cliente fictício"})
    assert c["priority"] == 8 and "external_ref" not in c
    assert owner.workspace_id
    for i in range(4):
        say(owner.workspace_id, f"Mensagem fictícia {i}", minutes_ago=10 - i)
    page = owner.ok("get", f"/contacts/{c['id']}/messages?limit=3")
    assert len(page["items"]) == 3 and page["next_cursor"]
    rest = owner.ok("get", f"/contacts/{c['id']}/messages?limit=3&cursor={page['next_cursor']}")
    assert len(rest["items"]) == 1
    msg = owner.ok("get", f"/messages/{page['items'][0]['id']}")
    assert msg["body"].startswith("Mensagem fictícia")
    ctx = owner.ok("get", f"/contacts/{c['id']}/context")
    assert ctx["contact"]["id"] == c["id"]
    assert [x["id"] for x in owner.ok("get", "/contacts?allowed=true")["items"]] == [c["id"]]
    assert owner.ok("get", "/contacts?q=inexistente")["items"] == []
    with session_scope() as db:
        db.execute(update(AuthSession).values(reauth_at=utcnow() - timedelta(hours=1)))
    assert owner.delete(f"/contacts/{c['id']}").status_code == 403
    owner.ok("post", "/auth/reauth", 204, json={"password": PASSWORD})
    owner.ok("delete", f"/contacts/{c['id']}", 204)


def test_inbox_filters_obligations_and_memory(owner: Api) -> None:
    c = allowed_contact(owner)
    assert owner.workspace_id
    say(owner.workspace_id, "Cadê o pagamento da parcela A?", minutes_ago=5)
    say(owner.workspace_id, "Podemos fazer uma reunião na quinta às 15h?", minutes_ago=1)
    analyze_pending()
    alerts = owner.ok("get", "/alerts")["items"]
    assert alerts
    a = alerts[0]
    owner.ok("post", f"/alerts/{a['id']}/read")
    assert all(x["state"] == "read" for x in owner.ok("get", "/alerts?state=read")["items"])
    assert all(x["band"] == a["band"] for x in owner.ok("get", f"/alerts?state=all&band={a['band']}")["items"])
    assert all(x["contact_id"] == c["id"] for x in owner.ok("get", f"/alerts?state=all&contact_id={c['id']}")["items"])
    obls = owner.ok("get", "/obligations?status=all")["items"]
    assert {o["kind"] for o in obls} >= {"collection", "meeting"}
    meeting = next(o for o in obls if o["kind"] == "meeting")
    r = owner.ok("post", f"/obligations/{meeting['id']}/confirm", json={"create": "event"})
    assert r["event_id"]
    owner.ok("post", f"/alerts/{a['id']}/resolve")
    assert owner.post(f"/obligations/{a['obligation_id']}/confirm", json={"create": "task"}).status_code == 409
    m = owner.ok("post", "/memory", 201, json={"title": "Canal preferido", "body": "Prefere contato por e-mail", "contact_id": c["id"], "kind": "preference"})
    assert m["status"] == "confirmed"
    m = owner.ok("patch", f"/memory/{m['id']}", json={"version": m["version"], "body": "Prefere contato pela manhã"})
    assert [x["body"] for x in owner.ok("get", f"/memory?contact_id={c['id']}")] == ["Prefere contato pela manhã"]
    owner.ok("delete", f"/memory/{m['id']}", 204)
    with session_scope() as db:
        assert db.scalars(select(Alert).where(Alert.id == a["id"])).one().state == "resolved"


def test_pagination_cursor_on_tasks(owner: Api) -> None:
    for i in range(5):
        owner.ok("post", "/tasks", 201, json={"title": f"T{i}"})
    p1 = owner.ok("get", "/tasks?view=all&limit=2")
    p2 = owner.ok("get", f"/tasks?view=all&limit=2&cursor={p1['next_cursor']}")
    p3 = owner.ok("get", f"/tasks?view=all&limit=2&cursor={p2['next_cursor']}")
    ids = [t["id"] for t in p1["items"] + p2["items"] + p3["items"]]
    assert len(ids) == len(set(ids)) == 5 and p3["next_cursor"] is None
    assert owner.get("/tasks?view=all&cursor=lixo").status_code == 422


def test_health_endpoints(owner: Api) -> None:
    assert owner.client.get("/health/live").json() == {"status": "ok"}
    from alembic.script import ScriptDirectory

    from tests.conftest import _alembic_cfg

    head = ScriptDirectory.from_config(_alembic_cfg()).get_current_head()
    ready = owner.client.get("/health/ready").json()
    assert ready["status"] == "ok" and ready["checks"]["database"] == "ok" and ready["checks"]["migration"] == head
    r = owner.client.get("/api/v1/tasks")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-request-id"]


def test_env_example_parses_as_shipped(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every `KEY=value` in .env.example (blank optional keys included) must load without a parse error."""
    from pathlib import Path

    from junin.config import get_settings

    # Repo root in a checkout, /app in the test image: the nearest parent that holds .env.example.
    example = next(p / ".env.example" for p in Path(__file__).resolve().parents if (p / ".env.example").is_file())
    values = {}
    for line in example.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    assert "EMBEDDINGS_DIMENSIONS" in values and values["EMBEDDINGS_DIMENSIONS"] == ""
    set_env(monkeypatch, **values)
    s = get_settings()
    assert s.embeddings_dimensions is None and s.embeddings_mode == "disabled"
    set_env(monkeypatch, EMBEDDINGS_DIMENSIONS="768", COOKIE_SECURE="")
    assert get_settings().embeddings_dimensions == 768 and get_settings().cookie_secure is None
