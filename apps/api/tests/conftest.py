"""Test harness: real PostgreSQL + Redis (local containers or CI services).

Environment defaults point to the disposable test containers documented in
README (ports 55432/56379). Nothing here talks to real external services:
LLM, Web Push and webhooks are exercised against local fakes/HTTP servers.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

_TMP = Path(os.environ.get("JUNIN_TEST_TMP", Path(__file__).resolve().parent / ".tmp"))
_TMP.mkdir(parents=True, exist_ok=True)

os.environ.update(
    {
        "APP_ENV": "test",
        "DATABASE_URL": os.environ.get("JUNIN_TEST_DATABASE_URL", "postgresql+psycopg://junin:junin_test_pw@127.0.0.1:55432/junin_test"),
        "REDIS_URL": os.environ.get("JUNIN_TEST_REDIS_URL", "redis://127.0.0.1:56379/0"),
        "SESSION_SECRET": "test-session-secret-0123456789abcdefghijklmnop",
        "CSRF_SECRET": "test-csrf-secret-0123456789abcdefghijklmnopqrst",
        "DATA_ENCRYPTION_KEY": "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY",
        "BACKUP_ENCRYPTION_KEY": "ZmVkY2JhOTg3NjU0MzIxMGZlZGNiYTk4NzY1NDMyMTA",
        "APP_BASE_URL": "http://localhost:3000",
        "ALLOWED_ORIGINS": "http://localhost:3000",
        "MCP_ENABLED": "true",
        "AI_MODE": "rules",
        "WA_MODE": "import",
        "WA_SERVICE_TOKEN": "test-wa-service-token-0123456789abcdefghijkl",
        "WA_HMAC_KEY": "test-wa-hmac-key-0123456789abcdefghijklmnopqrs",
        "MEDIA_DIR": str(_TMP / "media"),
        "TOMBSTONE_FILE": str(_TMP / "tombstones" / "tombstones.jsonl"),
        "BACKUP_DIR": str(_TMP / "backups"),
        "FIXTURE_MODE": "false",
    }
)
for _k in ("LLM_API_KEY", "GROK_WEBHOOK_URL", "GROK_WEBHOOK_SECRET", "VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "TRANSCRIBER_URL"):
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from junin.config import reset_settings_cache  # noqa: E402
from junin.db import get_engine, reset_engine, session_scope  # noqa: E402
from junin.security import ratelimit  # noqa: E402
from junin.security.crypto import reset_key_cache  # noqa: E402

PASSWORD = "SenhaForte123"
ORIGIN = "http://localhost:3000"
API = "/api/v1"


def _alembic_cfg() -> Any:
    from alembic.config import Config

    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.attributes["database_url"] = os.environ["DATABASE_URL"]
    return cfg


@pytest.fixture(scope="session", autouse=True)
def _schema() -> Iterator[None]:
    from alembic import command

    reset_settings_cache()
    reset_engine()
    cfg = _alembic_cfg()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield
    reset_engine()


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    with get_engine().begin() as conn:
        tables = [r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version'"))]
        conn.execute(text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " RESTART IDENTITY CASCADE"))
    ratelimit.reset()
    from junin.services import runtime

    runtime.invalidate()
    tomb = Path(os.environ["TOMBSTONE_FILE"])
    if tomb.exists():
        tomb.unlink()
    yield
    reset_settings_cache()
    reset_key_cache()
    runtime.invalidate()
    from junin.intelligence import llm

    llm.set_provider_override(None)
    from junin.services import semantic

    semantic.set_embedder_override(None)


def set_env(monkeypatch: pytest.MonkeyPatch, **values: str | None) -> None:
    for k, v in values.items():
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    reset_settings_cache()


@pytest.fixture(scope="session")
def app() -> Any:
    from junin.main import create_app

    return create_app()


@pytest.fixture(scope="session")
def mcp_client(app: Any) -> Iterator[TestClient]:
    """Client with lifespan running (required by the MCP session manager)."""
    with TestClient(app, base_url="http://localhost") as c:
        yield c


def make_owner(email: str = "titular@example.com", name: str = "Titular Teste", timezone: str = "America/Sao_Paulo") -> uuid.UUID:
    from sqlalchemy import select

    from junin.models import Membership
    from junin.services.auth import create_owner

    with session_scope() as db:
        user = create_owner(db, email, PASSWORD, name, timezone)
        db.flush()
        ws = db.scalar(select(Membership.workspace_id).where(Membership.user_id == user.id))
        assert ws is not None
        return ws


class Api:
    """Authenticated browser-like client (cookie session + CSRF header)."""

    def __init__(self, app: Any, email: str) -> None:
        self.client = TestClient(app, base_url="http://localhost")
        self.email = email
        self.workspace_id: uuid.UUID | None = None

    def login(self, password: str = PASSWORD) -> dict[str, Any]:
        r = self.client.post(f"{API}/auth/login", json={"email": self.email, "password": password}, headers={"Origin": ORIGIN})
        assert r.status_code == 200, r.text
        me: dict[str, Any] = r.json()
        self.client.headers["X-CSRF-Token"] = me["csrf_token"]
        self.client.headers["Origin"] = ORIGIN
        self.workspace_id = uuid.UUID(me["workspace_id"])
        return me

    def get(self, path: str, **kw: Any) -> Any:
        return self.client.get(API + path, **kw)

    def post(self, path: str, **kw: Any) -> Any:
        return self.client.post(API + path, **kw)

    def patch(self, path: str, **kw: Any) -> Any:
        return self.client.patch(API + path, **kw)

    def delete(self, path: str, **kw: Any) -> Any:
        return self.client.delete(API + path, **kw)

    def ok(self, method: str, path: str, status: int = 200, **kw: Any) -> Any:
        r = getattr(self, method)(path, **kw)
        assert r.status_code == status, f"{method.upper()} {path} -> {r.status_code}: {r.text}"
        return r.json() if r.content else None


@pytest.fixture
def owner(app: Any) -> Api:
    make_owner()
    api = Api(app, "titular@example.com")
    api.login()
    return api


@pytest.fixture
def other(app: Any) -> Api:
    make_owner("outro@example.com", "Outro Titular")
    api = Api(app, "outro@example.com")
    api.login()
    return api


def allowed_contact(api: Api, name: str = "Cliente Fictício", phone: str = "5500000000001") -> dict[str, Any]:
    c = api.ok("post", "/contacts", 201, json={"display_name": name, "phone": phone})
    return api.ok("post", f"/contacts/{c['id']}/allow", json={"confirm": True})  # type: ignore[no-any-return]


def run_outbox() -> int:
    """Drain the outbox synchronously, as dispatcher + Celery worker would."""
    from junin.db import new_session
    from junin.services import outbox

    total = 0
    for _ in range(20):
        published: list[uuid.UUID] = []
        db = new_session()
        try:
            outbox.dispatch(db, published.append)
            for oid in published:
                outbox.process(db, oid)
                total += 1
        finally:
            db.close()
        if not published:
            break
    return total


def analyze_pending() -> int:
    """Ingested messages -> windows -> analysis, skipping the debounce wait."""
    from junin.db import new_session
    from junin.intelligence import pipeline

    run_outbox()
    db = new_session()
    try:
        db.execute(text("UPDATE analysis_windows SET due_at = now() - interval '1 second' WHERE state = 'open'"))
        n = pipeline.enqueue_due_windows(db)
        db.commit()
    finally:
        db.close()
    run_outbox()
    return n
