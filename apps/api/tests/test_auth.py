"""T01 — authentication, CSRF, session expiry, logout and workspace isolation."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import update

from junin.db import session_scope
from junin.models import AuditEvent, AuthSession
from junin.timeutil import utcnow
from tests.conftest import API, ORIGIN, PASSWORD, Api, allowed_contact, make_owner


def test_login_success_sets_http_only_cookie_and_returns_csrf(app: Any) -> None:
    make_owner()
    api = Api(app, "titular@example.com")
    r = api.client.post(f"{API}/auth/login", json={"email": "TITULAR@example.com", "password": PASSWORD}, headers={"Origin": ORIGIN})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "junin_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie
    body = r.json()
    assert body["csrf_token"] and "password" not in r.text and "token_hash" not in r.text
    assert r.headers["cache-control"] == "no-store"


def test_login_wrong_password_is_generic_and_audited(app: Any) -> None:
    make_owner()
    api = Api(app, "titular@example.com")
    r1 = api.client.post(f"{API}/auth/login", json={"email": "titular@example.com", "password": "errada-Senha-1"})
    r2 = api.client.post(f"{API}/auth/login", json={"email": "ninguem@example.com", "password": "errada-Senha-1"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["detail"] == r2.json()["detail"]
    assert r1.headers["content-type"].startswith("application/problem+json")
    with session_scope() as db:
        assert db.query(AuditEvent).filter_by(action="auth.login", outcome="denied").count() == 1


def test_lockout_after_repeated_failures(app: Any) -> None:
    make_owner()
    api = Api(app, "titular@example.com")
    for _ in range(5):
        api.client.post(f"{API}/auth/login", json={"email": "titular@example.com", "password": "errada-Senha-1"})
    r = api.client.post(f"{API}/auth/login", json={"email": "titular@example.com", "password": PASSWORD})
    assert r.status_code == 429
    assert r.json()["code"] == "account_locked"


def test_unauthenticated_requests_are_rejected(app: Any) -> None:
    api = Api(app, "x@example.com")
    assert api.get("/tasks").status_code == 401
    assert api.get("/auth/me").status_code == 401


def test_csrf_required_for_mutations(owner: Api) -> None:
    del owner.client.headers["X-CSRF-Token"]
    r = owner.post("/tasks", json={"title": "Sem CSRF"})
    assert r.status_code == 403 and r.json()["code"] == "csrf_failed"
    owner.client.headers["X-CSRF-Token"] = "forjado"
    assert owner.post("/tasks", json={"title": "CSRF falso"}).status_code == 403
    # Safe methods do not need the header
    assert owner.get("/tasks").status_code == 200


def test_foreign_origin_rejected(owner: Api) -> None:
    r = owner.post("/tasks", json={"title": "Origem"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["code"] == "origin_denied"


def test_expired_session_is_rejected(owner: Api) -> None:
    with session_scope() as db:
        db.execute(update(AuthSession).values(expires_at=utcnow() - timedelta(minutes=1)))
    assert owner.get("/auth/me").status_code == 401


def test_logout_revokes_session(owner: Api) -> None:
    assert owner.post("/auth/logout").status_code == 204
    assert owner.get("/auth/me").status_code == 401


def test_reauth_required_for_sensitive_operations(owner: Api) -> None:
    with session_scope() as db:
        db.execute(update(AuthSession).values(reauth_at=utcnow() - timedelta(hours=1)))
    r = owner.get("/privacy/export")
    assert r.status_code == 403 and r.json()["code"] == "reauth_required"
    assert owner.post("/auth/reauth", json={"password": "errada-Senha-1"}).status_code == 401
    owner.ok("post", "/auth/reauth", 204, json={"password": PASSWORD})
    assert owner.get("/privacy/export").status_code == 200


def test_change_password_revokes_other_sessions(app: Any, owner: Api) -> None:
    second = Api(app, "titular@example.com")
    second.login()
    owner.ok("post", "/auth/change-password", 204, json={"current_password": PASSWORD, "new_password": "NovaSenhaForte456"})
    assert second.get("/auth/me").status_code == 401
    assert owner.get("/auth/me").status_code == 200


def test_weak_password_rejected_on_owner_creation() -> None:
    import pytest

    from junin.errors import AppError
    from junin.services.auth import create_owner

    with pytest.raises(AppError) as exc, session_scope() as db:
        create_owner(db, "fraca@example.com", "curta", "Fraca", "America/Sao_Paulo")
    assert exc.value.code == "weak_password"


def test_workspace_isolation_idor(owner: Api, other: Api) -> None:
    task = owner.ok("post", "/tasks", 201, json={"title": "Tarefa privada"})
    note = owner.ok("post", "/notes", 201, json={"title": "Nota privada", "body": "segredo fictício"})
    contact = allowed_contact(owner)
    lst = owner.ok("post", "/lists", 201, json={"name": "Lista privada"})
    for path in (f"/tasks/{task['id']}", f"/notes/{note['id']}", f"/contacts/{contact['id']}", f"/lists/{lst['id']}", f"/contacts/{contact['id']}/messages"):
        r = other.get(path)
        assert r.status_code == 404, path
    assert other.patch(f"/tasks/{task['id']}", json={"version": 1, "title": "invadido"}).status_code == 404
    assert other.delete(f"/notes/{note['id']}").status_code == 404
    # Cross-workspace references are rejected too
    assert other.post("/tasks", json={"title": "x", "list_id": lst["id"]}).status_code in (404, 422)
    assert other.ok("get", "/tasks?view=all")["items"] == []
    assert all(h["id"] != note["id"] for h in other.ok("get", "/search?q=privada")["items"])
