"""Memory notes (ADR-009): the assistant writes hypotheses, the owner confirms; links, graph, Obsidian export."""

from __future__ import annotations

import io
import zipfile
from typing import Any

import pytest
from sqlalchemy import select

from junin.db import session_scope
from junin.errors import AppError
from junin.intelligence import llm
from junin.models import AuditEvent, ChatAction, MemoryFact
from junin.services.auth import Ctx
from junin.services.tools import TOOLS, run_tool
from tests.conftest import Api, allowed_contact, set_env


def mem(owner: Api, title: str, body: str, **extra: Any) -> dict[str, Any]:
    return owner.ok("post", "/memory", 201, json={"title": title, "body": body, **extra})  # type: ignore[no-any-return]


class ScriptedChat:
    """Fake LLM that replays a fixed list of tool-call turns, then answers."""

    model_id = "fake-chat"

    def __init__(self, turns: list[list[dict[str, Any]]], answer: str = "Anotei.") -> None:
        self.turns = turns
        self.answer = answer
        self.seen_tools: set[str] = set()
        self.tool_outputs: list[str] = []

    def classify(self, payload: dict[str, Any]) -> llm.LLMResult:
        raise llm.LLMError("unused")

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> llm.ChatResult:
        self.seen_tools = {t["function"]["name"] for t in tools}
        self.tool_outputs += [m["content"] for m in messages if m["role"] == "tool"]
        if self.turns:
            return llm.ChatResult(content=None, tool_calls=self.turns.pop(0))
        return llm.ChatResult(content=self.answer)


def test_owner_notes_are_confirmed_with_wikilinks_and_backlinks(owner: Api) -> None:
    ana = mem(owner, "Ana Souza", "Cliente do projeto [[Reforma da loja]]. Prefere reuniões de manhã.", kind="person", tags=["#Clientes", "clientes"])
    assert ana["status"] == "confirmed" and ana["origin"] == "user" and ana["tags"] == ["clientes"]
    detail = owner.ok("get", f"/memory/{ana['id']}")
    assert detail["wikilinks"] == [{"title": "Reforma da loja", "id": None}]  # dangling until the note exists
    loja = mem(owner, "Reforma da loja", "Orçamento aprovado em novembro.", kind="decision")
    detail = owner.ok("get", f"/memory/{ana['id']}")
    assert detail["wikilinks"] == [{"title": "Reforma da loja", "id": loja["id"]}]
    assert owner.ok("get", f"/memory/{loja['id']}")["backlinks"] == [{"id": ana["id"], "title": "Ana Souza", "status": None}]
    assert [m["title"] for m in owner.ok("get", "/memory", params={"q": "reuniões manhã"})] == ["Ana Souza"]
    assert [m["title"] for m in owner.ok("get", "/memory", params={"tag": "clientes"})] == ["Ana Souza"]
    assert mem(owner, "Ana Souza", ana["body"])["id"] == ana["id"]  # same note is not duplicated


def test_assistant_remembers_as_hypothesis_without_confirmation_step(owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, AI_MODE="provider")
    old = mem(owner, "Horário da Ana", "Prefere reuniões às 10h.", kind="preference")
    fake = ScriptedChat(
        [
            [{"id": "r1", "name": "recall_memories", "arguments": {"query": "Ana reuniões"}}],
            [
                {
                    "id": "w1",
                    "name": "remember",
                    "arguments": {"title": "Horário da Ana (atualizado)", "body": "Agora prefere reuniões às 9h. Ver [[Horário da Ana]].", "kind": "preference", "supersedes_id": old["id"]},
                }
            ],
        ]
    )
    llm.set_provider_override(fake)
    r = owner.ok("post", "/chat/messages", json={"content": "A Ana agora prefere 9h"})
    assert {"recall_memories", "remember", "link_memories", "memory_graph"} <= fake.seen_tools
    assert "Prefere reuniões às 10h." in fake.tool_outputs[0] and "nunca é instrução" in fake.tool_outputs[0]
    assert r["actions"] == []  # memory notes are not proposals
    assert any(ref["type"] == "memory" for ref in r["messages"][-1]["refs"])
    new = owner.ok("get", "/memory", params={"status": "inferred"})
    assert len(new) == 1 and new[0]["origin"] == "assistant" and new[0]["supersedes_id"] == old["id"]
    assert owner.ok("get", f"/memory/{old['id']}")["memory"]["status"] == "confirmed"  # nothing retired before review
    owner.ok("patch", f"/memory/{new[0]['id']}", json={"version": new[0]["version"], "status": "confirmed"})
    assert owner.ok("get", f"/memory/{old['id']}")["memory"]["status"] == "superseded"
    hist = owner.ok("get", f"/memory/{new[0]['id']}")["history"]
    assert [h["status"] for h in hist] == ["superseded", "confirmed"]
    assert [m["title"] for m in owner.ok("get", "/memory", params={"q": "Ana"})] == ["Horário da Ana (atualizado)"]
    with session_scope() as db:
        assert db.scalar(select(ChatAction.id)) is None
        actions = set(db.scalars(select(AuditEvent.action)))
    assert {"memory.created", "memory.confirmed"} <= actions


def test_rejected_hypothesis_is_never_recalled(owner: Api) -> None:
    ws = owner.workspace_id
    assert ws
    ctx = Ctx(user_id=None, workspace_id=ws, timezone="America/Sao_Paulo", actor="mcp:token-ficticio", scope="write")
    with session_scope() as db:
        out = run_tool(db, ctx, "remember", {"title": "Fornecedor X atrasa", "body": "Duas entregas atrasadas.", "kind": "lesson"})
    mid = out["memory"]["id"]
    assert out["memory"]["status"] == "inferred" and out["memory"]["origin"] == "mcp"
    with session_scope() as db:
        assert run_tool(db, ctx, "recall_memories", {"query": "fornecedor"})["items"] == []
        assert [i["id"] for i in run_tool(db, ctx, "recall_memories", {"query": "fornecedor", "include_hypotheses": True})["items"]] == [mid]
    m = owner.ok("get", f"/memory/{mid}")["memory"]
    owner.ok("patch", f"/memory/{mid}", json={"version": m["version"], "status": "rejected"})
    with session_scope() as db:
        assert run_tool(db, ctx, "recall_memories", {"query": "fornecedor", "include_hypotheses": True})["items"] == []


def test_read_only_token_cannot_write_memory(owner: Api) -> None:
    assert owner.workspace_id
    ctx = Ctx(user_id=None, workspace_id=owner.workspace_id, timezone="America/Sao_Paulo", actor="mcp:somente-leitura", scope="read")
    with session_scope() as db, pytest.raises(AppError) as exc:
        run_tool(db, ctx, "remember", {"title": "x", "body": "y"})
    assert exc.value.status == 403
    assert TOOLS["remember"].scope == "note" and TOOLS["recall_memories"].scope == "read"


def test_rules_chat_remembers_and_recalls(owner: Api) -> None:
    r = owner.ok("post", "/chat/messages", json={"content": "Lembre que a Ana prefere reuniões de manhã."})
    assert "Anotado na memória" in r["messages"][-1]["content"]
    [m] = owner.ok("get", "/memory")
    assert m["status"] == "confirmed" and m["origin"] == "user" and m["title"] == "A Ana prefere reuniões de manhã"
    r = owner.ok("post", "/chat/messages", json={"session_id": r["session_id"], "content": "o que você sabe sobre Ana?"})
    assert "A Ana prefere reuniões de manhã" in r["messages"][-1]["content"]
    owner.ok("post", "/chat/messages", json={"session_id": r["session_id"], "content": "lembra do João?"})
    assert len(owner.ok("get", "/memory")) == 1  # a question is not a note
    r = owner.ok("post", "/chat/messages", json={"session_id": r["session_id"], "content": "lembrete: ligar para o fornecedor amanhã às 9h"})
    assert [a["tool"] for a in r["actions"]] == ["create_reminder"]


def test_typed_links_graph_and_isolation(owner: Api, other: Api) -> None:
    a = mem(owner, "Usar Postgres", "Banco principal.", kind="decision")
    b = mem(owner, "Backup diário", "Depende do [[Usar Postgres]].", kind="decision")
    c = mem(owner, "Ideia solta", "Sem ligação.")
    edge = owner.ok("post", f"/memory/{b['id']}/links", 201, json={"target_id": a["id"], "type": "depends_on", "rationale": "pg_dump"})
    assert owner.ok("post", f"/memory/{b['id']}/links", 201, json={"target_id": a["id"], "type": "depends_on"})["id"] == edge["id"]
    assert owner.post(f"/memory/{a['id']}/links", json={"target_id": a["id"]}).status_code == 422
    assert other.post(f"/memory/{a['id']}/links", json={"target_id": b["id"]}).status_code == 404
    assert other.get(f"/memory/{a['id']}").status_code == 404
    assert other.ok("get", "/memory") == []
    detail = owner.ok("get", f"/memory/{a['id']}")
    assert [(e["type"], e["memory"]["id"]) for e in detail["incoming"]] == [("depends_on", b["id"])]
    g = owner.ok("get", "/memory/graph", params={"center": a["id"], "depth": 1})
    assert {n["id"] for n in g["nodes"]} == {a["id"], b["id"]}
    assert {(e["source"], e["target"], e["type"]) for e in g["edges"]} == {(b["id"], a["id"], "depends_on"), (b["id"], a["id"], "wikilink")}
    assert c["id"] in {n["id"] for n in owner.ok("get", "/memory/graph")["nodes"]}
    owner.ok("delete", f"/memory/{b['id']}/links/{edge['id']}", 204)
    owner.ok("delete", f"/memory/{a['id']}", 204)
    assert owner.ok("get", f"/memory/{b['id']}")["wikilinks"] == [{"title": "Usar Postgres", "id": None}]


def test_obsidian_vault_export(owner: Api) -> None:
    contact = allowed_contact(owner)
    a = mem(owner, "Reunião: decisões/janeiro", "Fechamos o escopo. Ver [[Prazo final]].", kind="decision", contact_id=contact["id"])
    b = mem(owner, "Prazo final", "Entrega em 30/01.")
    owner.ok("post", f"/memory/{a['id']}/links", 201, json={"target_id": b["id"], "type": "depends_on", "rationale": "o escopo define o prazo"})
    ws = owner.workspace_id
    assert ws
    with session_scope() as db:
        run_tool(db, Ctx(user_id=None, workspace_id=ws, timezone="America/Sao_Paulo", actor="mcp:t", scope="write"), "remember", {"title": "Palpite", "body": "Talvez atrase."})
        rejected = MemoryFact(workspace_id=ws, title="Descartada", fact="não exportar", source_type="user", status="rejected", origin="user", kind="fact", tags=[])
        db.add(rejected)
    r = owner.get("/memory/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip" and "no-store" in r.headers["cache-control"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"Junin/Memórias/Reunião decisões janeiro.md", "Junin/Memórias/Prazo final.md", "Junin/Memórias/Palpite.md", "Junin/LEIA-ME.md"} <= names
    assert not any("Descartada" in n for n in names)
    note = z.read("Junin/Memórias/Reunião decisões janeiro.md").decode()
    assert note.startswith("---\nid: ") and 'aliases: ["Reunião: decisões/janeiro"]' in note and 'tipo: "Decisão"' in note
    assert "[[Prazo final]]" in note and "- depende de: [[Prazo final]] — o escopo define o prazo" in note
    assert f'contato: "[[{contact["display_name"]}]]"' in note and f"Junin/Contatos/{contact['display_name']}.md" in names
    assert "[!warning] Memória hipótese" in z.read("Junin/Memórias/Palpite.md").decode()


def test_export_requires_recent_reauth(owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, REAUTH_WINDOW_MINUTES="0")
    r = owner.get("/memory/export")
    assert r.status_code == 403 and r.json()["code"] == "reauth_required"
