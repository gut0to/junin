"""ADR-010 — settings edited from the screen: WhatsApp, AI, MCP, auto actions and the chat picker."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from junin.db import session_scope
from junin.models import AppSetting, AuditEvent, AuthSession, Connection, Contact
from junin.services import runtime
from junin.timeutil import utcnow
from tests.conftest import PASSWORD, Api, set_env
from tests.test_ingest import signed
from tests.test_mcp_chat import rpc, token


def expire_reauth() -> None:
    with session_scope() as db:
        db.execute(update(AuthSession).values(reauth_at=utcnow() - timedelta(hours=1)))


def test_defaults_come_from_env(owner: Api) -> None:
    v = owner.ok("get", "/settings/runtime")
    assert v["version"] == 0
    assert v["whatsapp_enabled"] is False and v["whatsapp_available"] is True
    assert v["ai_provider"] == "rules" and v["llm_active"] is False and v["llm_key_set"] is False
    assert v["mcp_enabled"] is True and v["auto_actions"] is False
    assert {p["id"] for p in v["presets"]} == {"gemini", "xai", "openai"}


def test_sensitive_changes_need_recent_password_and_version(owner: Api) -> None:
    expire_reauth()
    r = owner.patch("/settings/runtime", json={"version": 0, "mcp_enabled": False})
    assert r.status_code == 403 and r.json()["code"] == "reauth_required"
    # Non-sensitive toggles do not ask for the password again.
    v = owner.ok("patch", "/settings/runtime", json={"version": 0, "auto_actions": True})
    assert v["auto_actions"] is True and v["version"] == 1
    assert owner.patch("/settings/runtime", json={"version": 0, "auto_actions": False}).status_code == 409
    owner.ok("post", "/auth/reauth", 204, json={"password": PASSWORD})
    v = owner.ok("patch", "/settings/runtime", json={"version": 1, "mcp_enabled": False})
    assert v["mcp_enabled"] is False
    with session_scope() as db:
        ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "settings.runtime_updated")).all()
        assert len(ev) == 2


def test_ai_key_is_encrypted_never_returned_and_turns_the_provider_on(owner: Api) -> None:
    secret = "chave-ficticia-gemini-0123456789"
    v = owner.ok("patch", "/settings/runtime", json={"version": 0, "ai_provider": "gemini", "llm_api_key": secret})
    assert v["llm_key_set"] is True and v["llm_active"] is True
    assert v["llm_base_url"].startswith("https://generativelanguage.googleapis.com/")
    assert secret not in str(v)
    with session_scope() as db:
        row = db.get(AppSetting, 1)
        assert row is not None and secret not in str(row.data) and secret not in str(row.secrets)
    s = runtime.effective()
    assert s.llm_configured and s.llm_api_key == secret and "generativelanguage.googleapis.com" in s.llm_hosts
    assert owner.ok("get", "/integrations")["ai"]["engine"] == "provider"
    # Back to rules: the key stays stored but is not used.
    v = owner.ok("patch", "/settings/runtime", json={"version": 1, "ai_provider": "rules"})
    assert v["llm_active"] is False and v["llm_key_set"] is True
    v = owner.ok("patch", "/settings/runtime", json={"version": 2, "llm_api_key": ""})
    assert v["llm_key_set"] is False


@pytest.mark.parametrize(
    "url",
    ["http://api.exemplo.com/v1", "https://localhost/v1", "https://127.0.0.1/v1", "https://10.0.0.5/v1", "https://api/v1", "https://redis.internal/v1"],
)
def test_custom_provider_must_be_public_https(owner: Api, url: str) -> None:
    r = owner.patch("/settings/runtime", json={"version": 0, "ai_provider": "custom", "llm_base_url": url, "llm_model": "m"})
    assert r.status_code == 422, r.text


def test_custom_provider_requires_address(owner: Api) -> None:
    r = owner.patch("/settings/runtime", json={"version": 0, "ai_provider": "custom"})
    assert r.status_code == 422 and r.json()["code"] == "base_url_required"


def test_ai_test_button_uses_typed_or_stored_key(owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    from junin.intelligence import llm

    calls: list[tuple[str, str, str]] = []

    def fake_probe(base_url: str, model: str, api_key: str, *_: Any, **__: Any) -> llm.ProbeResult:
        calls.append((base_url, model, api_key))
        good = api_key == "chave-boa-0123456789"
        return llm.ProbeResult(good, "ok" if good else "http_401", 12, None if good else "API key not valid")

    monkeypatch.setattr(llm, "probe", fake_probe)
    assert owner.post("/settings/runtime/test-ai", json={"provider": "gemini"}).json()["code"] == "api_key_required"
    r = owner.ok("post", "/settings/runtime/test-ai", json={"provider": "gemini", "api_key": "chave-ruim-0123456789"})
    assert r == {"ok": False, "code": "http_401", "message": "Chave de API recusada pelo provedor.", "latency_ms": 12, "detail": "API key not valid", "suggestions": []}
    assert calls[-1][1] == "gemini-flash-lite-latest"
    owner.ok("patch", "/settings/runtime", json={"version": 0, "ai_provider": "xai", "llm_api_key": "chave-boa-0123456789"})
    r = owner.ok("post", "/settings/runtime/test-ai", json={"provider": "xai"})
    assert r["ok"] is True
    assert calls[-1] == ("https://api.x.ai/v1", "grok-3-mini", "chave-boa-0123456789")
    assert owner.post("/settings/runtime/test-ai", json={"provider": "custom", "base_url": "https://10.1.1.1", "model": "x", "api_key": "k" * 10}).status_code == 422


def test_mcp_can_be_switched_off_from_the_screen(owner: Api, mcp_client: TestClient) -> None:
    t = token(owner, "read")
    assert rpc(mcp_client, t, "tools/list").status_code == 200
    owner.ok("patch", "/settings/runtime", json={"version": 0, "mcp_enabled": False})
    assert rpc(mcp_client, t, "tools/list").status_code == 404


def test_semantic_toggle_only_turns_off(owner: Api) -> None:
    v = owner.ok("patch", "/settings/runtime", json={"version": 0, "semantic_enabled": True})
    assert v["semantic_enabled"] is False and v["semantic_available"] is False  # nothing configured in .env


# ---------------------------------------------------------------- WhatsApp from the screen


def test_connect_button_turns_whatsapp_on_and_off(owner: Api) -> None:
    # .env says import; the collector is told to stay idle.
    cfg = signed(owner.client, "GET", "/internal/collector/config").json()
    assert cfg["desired_state"] == "stopped" and cfg["allowlist"] == []
    st = owner.ok("get", "/integrations")["whatsapp"]
    assert st["status"] == "disabled" and st["available"] is True
    st = owner.ok("post", "/integrations/whatsapp/start", json={"confirm_terms": True, "auto_actions": True})
    assert st["mode"] == "web" and st["auto_actions"] is True
    assert owner.ok("get", "/settings/runtime")["whatsapp_enabled"] is True
    cfg = signed(owner.client, "GET", "/internal/collector/config").json()
    assert cfg["desired_state"] == "running" and cfg["connection_id"]
    v = owner.ok("get", "/settings/runtime")
    owner.ok("patch", "/settings/runtime", json={"version": v["version"], "whatsapp_enabled": False})
    cfg = signed(owner.client, "GET", "/internal/collector/config").json()
    assert cfg["desired_state"] == "stopped"


def test_connect_without_internal_tokens_is_refused(owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, WA_SERVICE_TOKEN="", WA_HMAC_KEY="")
    r = owner.post("/integrations/whatsapp/start", json={"confirm_terms": True})
    assert r.status_code == 409 and r.json()["code"] == "wa_unavailable"
    assert owner.ok("get", "/integrations")["whatsapp"]["available"] is False
    assert signed(owner.client, "GET", "/internal/collector/config", key="", token="").status_code == 404


def test_chat_picker_lists_names_only_and_monitors_on_confirmation(owner: Api) -> None:
    owner.ok("post", "/integrations/whatsapp/start", json={"confirm_terms": True})
    with session_scope() as db:
        cid = str(db.scalars(select(Connection)).one().id)
    chats = [
        {"ref": "5500000000007@c.us", "name": "Fornecedor Fictício", "last_at": utcnow().isoformat()},
        {"ref": "120363000000000000@g.us", "name": "Grupo Fictício", "last_at": None},
    ]
    # Not requested yet: the collector may not push the list on its own.
    assert signed(owner.client, "POST", "/internal/collector/chats", {"connection_id": cid, "chats": chats}).status_code == 409
    assert signed(owner.client, "GET", "/internal/collector/config").json()["list_chats"] is False
    assert owner.ok("get", "/integrations/whatsapp/chats") == {"status": "waiting_connection", "items": []}
    assert signed(owner.client, "GET", "/internal/collector/config").json()["list_chats"] is True
    assert signed(owner.client, "POST", "/internal/collector/chats", {"connection_id": cid, "chats": chats}).status_code == 204
    listed = owner.ok("get", "/integrations/whatsapp/chats")
    assert listed["status"] == "ready"
    assert [(i["name"], i["hint"], i["monitored"]) for i in listed["items"]] == [("Fornecedor Fictício", "…0007", False)]
    assert "5500000000007" not in str(listed)  # only a hint of the number leaves the server
    chat_id = listed["items"][0]["id"]
    r = owner.post("/integrations/whatsapp/chats/monitor", json={"chat_id": chat_id, "confirm": False})
    assert r.status_code == 422
    out = owner.ok("post", "/integrations/whatsapp/chats/monitor", json={"chat_id": chat_id, "confirm": True})
    with session_scope() as db:
        c = db.get(Contact, out["contact_id"])
        assert c is not None and c.allowed and c.professional and c.display_name == "Fornecedor Fictício"
    assert signed(owner.client, "GET", "/internal/collector/config").json()["allowlist"] == [{"ref": "5500000000007@c.us", "audio": False}]
    assert owner.ok("get", "/integrations/whatsapp/chats")["items"][0]["monitored"] is True
    # Picking it again reuses the same contact.
    again = owner.ok("post", "/integrations/whatsapp/chats/monitor", json={"chat_id": chat_id, "confirm": True})
    assert again["contact_id"] == out["contact_id"]
    # Unlinking forgets the list.
    owner.ok("post", "/integrations/whatsapp/logout")
    assert owner.get("/integrations/whatsapp/chats").status_code == 409


def test_chat_picker_requires_whatsapp_linked(owner: Api) -> None:
    assert owner.get("/integrations/whatsapp/chats").status_code == 409
    r = owner.post("/integrations/whatsapp/chats/monitor", json={"chat_id": "x" * 24, "confirm": True})
    assert r.status_code == 409


def test_monitor_all_direct_chats_creates_contacts_but_respects_exclusions(owner: Api) -> None:
    from tests.test_ingest import envelope

    st = owner.ok("post", "/integrations/whatsapp/start", json={"confirm_terms": True, "monitor_all_direct": True})
    assert st["mode"] == "web"
    assert owner.ok("get", "/settings/runtime")["wa_monitor_all_direct"] is True
    with session_scope() as db:
        cid = str(db.scalars(select(Connection)).one().id)
    cfg = signed(owner.client, "GET", "/internal/collector/config").json()
    assert cfg["monitor_all_direct"] is True and cfg["blocklist"] == [] and cfg["allowlist"] == []

    def send(ref: str, **over: Any) -> dict[str, Any]:
        env = envelope(ref, source="whatsapp_web", connection_id=cid, **over)
        res: dict[str, Any] = signed(owner.client, "POST", "/internal/ingest/messages", {"envelopes": [env]}).json()["results"][0]
        return res

    # A chat never picked: its first message creates the contact, already monitored, with the chat's name.
    assert send("5500000000021@c.us", contact_name="Cliente Fictícia")["status"] == "created"
    assert send("5500000000022@c.us")["status"] == "created"
    with session_scope() as db:
        names = {c.display_name: c.allowed for c in db.scalars(select(Contact).where(Contact.source == "whatsapp"))}
        assert names == {"Cliente Fictícia": True, "WhatsApp …0022": True}
        assert db.scalar(select(AuditEvent).where(AuditEvent.action == "contact.created", AuditEvent.actor == "system:collector")) is not None
    # Groups never get in, whatever the collector sends.
    assert send("120363000000000000@g.us", chat_kind="group")["status"] == "rejected"

    # Stopping one contact and blocking another keeps them out, and the collector learns both refs.
    contacts = {c["display_name"]: c["id"] for c in owner.ok("get", "/contacts")["items"]}
    owner.ok("post", f"/contacts/{contacts['Cliente Fictícia']}/revoke")
    owner.ok("post", f"/contacts/{contacts['WhatsApp …0022']}/block")
    assert send("5500000000021@c.us")["code"] == "contact_not_allowed"
    assert send("5500000000022@c.us")["code"] == "contact_not_allowed"
    cfg = signed(owner.client, "GET", "/internal/collector/config").json()
    assert sorted(cfg["blocklist"]) == ["5500000000021@c.us", "5500000000022@c.us"]

    # Switching the mode off goes back to picked chats only.
    expire_reauth()
    v = owner.ok("get", "/settings/runtime")
    assert owner.patch("/settings/runtime", json={"version": v["version"], "wa_monitor_all_direct": False}).status_code == 403
    owner.ok("post", "/auth/reauth", 204, json={"password": PASSWORD})
    owner.ok("patch", "/settings/runtime", json={"version": v["version"], "wa_monitor_all_direct": False})
    assert send("5500000000023@c.us")["code"] == "contact_not_allowed"
    assert signed(owner.client, "GET", "/internal/collector/config").json()["monitor_all_direct"] is False
