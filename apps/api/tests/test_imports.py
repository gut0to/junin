"""T13 — CSV/JSON/TXT/WhatsApp export preview, errors, dedupe, rollback, ambiguous dates, size."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from junin.db import session_scope
from junin.models import ImportRow, Message, Note, Reminder, Task
from tests.conftest import Api, allowed_contact

# Repo root in a checkout, /app in the test image: the nearest parent that holds fixtures/.
ROOT = next(p for p in Path(__file__).resolve().parents if (p / "fixtures" / "scenarios.json").is_file())


def preview(api: Api, name: str, content: bytes, status: int = 200, **form: Any) -> Any:
    files = {"file": (name, content, "text/plain")}
    data = {k: (json.dumps(v) if isinstance(v, dict) else str(v)) for k, v in form.items()}
    return api.ok("post", "/imports/preview", status, files=files, data=data)


def test_mindlist_csv_preview_commit_and_rollback(owner: Api) -> None:
    raw = (ROOT / "fixtures" / "mindlist-import.csv").read_bytes()
    p = preview(owner, "mindlist.csv", raw)
    assert p["kind"] == "csv" and p["counts"]["valid"] == p["counts"]["total"] >= 4
    assert p["mapping"]["title"] == "title"
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Task)) == 0  # preview writes nothing visible
    b = owner.ok("post", f"/imports/{p['batch_id']}/commit", json={"mode": "all_or_nothing"})
    assert b["status"] == "committed" and b["counts"]["applied"] == p["counts"]["valid"]
    tasks = owner.ok("get", "/tasks?view=all")["items"]
    assert {t["title"] for t in tasks} >= {"Revisar proposta", "Conferir cobrança", "Revisar pendências"}
    assert all(t["origin"] == "import" for t in tasks)
    assert any(t["recurrence_rule"] == "FREQ=WEEKLY;BYDAY=MO" for t in tasks)
    with session_scope() as db:
        assert (db.scalar(select(func.count()).select_from(Reminder)) or 0) >= 1
        assert (db.scalar(select(func.count()).select_from(Note)) or 0) >= 1
        # copied row contents are purged after apply
        assert all(r.data_enc is None for r in db.scalars(select(ImportRow)))
    # same file again: duplicates detected
    p2 = preview(owner, "mindlist.csv", raw)
    assert p2["counts"]["duplicate"] == p2["counts"]["total"] and p2["warnings"]
    owner.ok("delete", f"/imports/{p2['batch_id']}", 204)
    # edit one task, then rollback: edited item is preserved as conflict
    t = next(t for t in tasks if t["title"] == "Revisar proposta")
    owner.ok("patch", f"/tasks/{t['id']}", json={"version": t["version"], "title": "Revisar proposta (editada)"})
    rb = owner.ok("post", f"/imports/{p['batch_id']}/rollback")
    assert rb["status"] == "rollback_partial" and rb["counts"]["conflicts"] == 1
    remaining = [t["title"] for t in owner.ok("get", "/tasks?view=all")["items"]]
    assert remaining == ["Revisar proposta (editada)"]


def test_row_errors_all_or_nothing_vs_partial(owner: Api) -> None:
    csv = b"title;due_date;type\nBoa linha;2026-12-10;task\n;2026-12-10;task\nData ruim;32/13/2026;task\n"
    p = preview(owner, "tarefas.csv", csv)
    assert p["delimiter"] == ";" and p["counts"]["error"] == 2
    assert {e["row"] for e in p["errors"]} == {2, 3}
    r = owner.post(f"/imports/{p['batch_id']}/commit", json={"mode": "all_or_nothing"})
    assert r.status_code == 422 and r.json()["code"] == "rows_with_errors"
    assert owner.ok("get", "/tasks?view=all")["items"] == []
    b = owner.ok("post", f"/imports/{p['batch_id']}/commit", json={"mode": "partial"})
    assert b["status"] == "partial" and b["counts"]["applied"] == 1
    assert owner.post(f"/imports/{p['batch_id']}/commit", json={"mode": "partial"}).status_code == 409


def test_local_dates_need_confirmation(owner: Api) -> None:
    csv = b"title,due_at\nSem fuso,2026-12-10T10:00\n"
    p = preview(owner, "x.csv", csv)
    assert p["counts"]["error"] == 1
    p = preview(owner, "x.csv", csv, accept_local_dates="true")
    assert p["counts"]["valid"] == 1
    owner.ok("post", f"/imports/{p['batch_id']}/commit", json={})
    t = owner.ok("get", "/tasks?view=all")["items"][0]
    assert t["due_at"] == "2026-12-10T13:00:00Z"  # 10:00 America/Sao_Paulo


def test_json_and_txt_notes_and_custom_mapping(owner: Api) -> None:
    items = [{"id": "j1", "kind": "nota", "name": "Nota JSON", "text": "conteúdo"}]
    p = preview(owner, "dados.json", json.dumps(items).encode(), mapping={"external_id": "id", "type": "kind", "title": "name", "body": "text"})
    assert p["kind"] == "json" and p["counts"]["valid"] == 1
    owner.ok("post", f"/imports/{p['batch_id']}/commit", json={})
    p = preview(owner, "notas.txt", b"Primeira nota\nlinha 2\n---\nSegunda nota\n")
    assert p["kind"] == "txt_notes" and p["counts"]["valid"] == 2
    owner.ok("post", f"/imports/{p['batch_id']}/commit", json={})
    titles = {n["title"] for n in owner.ok("get", "/notes")["items"]}
    assert titles == {"Nota JSON", "Primeira nota", "Segunda nota"}


def test_invalid_and_oversized_files(owner: Api) -> None:
    preview(owner, "vazio.csv", b"", 422)
    preview(owner, "ruim.json", b"{nao json", 422)
    big = b"title\n" + b"x" * (10 * 1024 * 1024 + 10)
    preview(owner, "grande.csv", big, 413)


WA_EXPORT = """02/12/2026 09:00 - Titular Teste: Vou conferir o pagamento até amanhã.
02/12/2026 09:01 - Cliente Fictício: Cadê o pagamento? Preciso até amanhã.
02/12/2026 09:02 - Cliente Fictício: <Mídia oculta>
continua na linha seguinte
"""


def test_whatsapp_export_import_requires_allowed_contact_and_confirmation(owner: Api) -> None:
    c = owner.ok("post", "/contacts", 201, json={"display_name": "Cliente Fictício", "phone": "5500000000001"})
    r = owner.post("/imports/preview", files={"file": ("conversa.txt", WA_EXPORT.encode(), "text/plain")}, data={"contact_id": c["id"], "owner_name": "Titular Teste"})
    assert r.status_code == 403
    owner.ok("post", f"/contacts/{c['id']}/allow", json={"confirm": True})
    p = preview(owner, "conversa.txt", WA_EXPORT.encode(), contact_id=c["id"], owner_name="Titular Teste")
    assert p["kind"] == "whatsapp_txt" and p["counts"]["valid"] == 3
    assert "date_order" in p["requires_confirmation"]  # 02/12 could be Feb 12
    directions = [s["direction"] for s in p["sample"]]
    assert directions == ["outgoing", "incoming", "incoming"]
    assert owner.post(f"/imports/{p['batch_id']}/commit", json={}).status_code == 422
    b = owner.ok("post", f"/imports/{p['batch_id']}/commit", json={"confirm_dates": True})
    assert b["counts"]["applied"] == 3
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(Message)) == 3


def test_whatsapp_group_export_rejected(owner: Api) -> None:
    c = allowed_contact(owner)
    group = "02/12/2026 09:00 - A: oi\n02/12/2026 09:01 - B: oi\n02/12/2026 09:02 - C: oi\n"
    r = owner.post("/imports/preview", files={"file": ("grupo.txt", group.encode(), "text/plain")}, data={"contact_id": c["id"], "owner_name": "A"})
    assert r.status_code == 422 and r.json()["code"] == "group_export_rejected"
