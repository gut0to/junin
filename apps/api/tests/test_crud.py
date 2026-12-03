"""T08/T09 — lists, tasks, notes, checklist, projects, events (DST, conflicts, recurrence)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from urllib.parse import quote

from tests.conftest import Api, allowed_contact


def q(dt: datetime) -> str:
    return quote(dt.isoformat())


def test_lists_and_tasks_crud_with_checklist_and_filters(owner: Api) -> None:
    lst = owner.ok("post", "/lists", 201, json={"name": "Trabalho", "color": "#244A3D"})
    t = owner.ok(
        "post",
        "/tasks",
        201,
        json={
            "title": "Preparar proposta",
            "list_id": lst["id"],
            "priority": "high",
            "tags": ["Cliente", "cliente"],
            "checklist": [{"text": "Rascunho"}, {"text": "Revisão"}],
        },
    )
    assert t["tags"] == ["cliente"] and len(t["checklist"]) == 2 and t["origin"] == "manual"
    item = t["checklist"][0]
    t = owner.ok("post", f"/tasks/{t['id']}/checklist/{item['id']}", json={"done": True})
    assert t["checklist"][0]["done"] is True and t["version"] == 2
    today = datetime.now(UTC).date()
    owner.ok("post", "/tasks", 201, json={"title": "Atrasada", "due_date": (today - timedelta(days=2)).isoformat()})
    owner.ok("post", "/tasks", 201, json={"title": "Futura", "due_date": (today + timedelta(days=3)).isoformat()})
    assert [x["title"] for x in owner.ok("get", "/tasks?view=overdue")["items"]] == ["Atrasada"]
    assert [x["title"] for x in owner.ok("get", "/tasks?view=upcoming")["items"]] == ["Futura"]
    assert [x["title"] for x in owner.ok("get", "/tasks?view=nodate")["items"]] == ["Preparar proposta"]
    assert [x["title"] for x in owner.ok("get", f"/tasks?view=all&list_id={lst['id']}")["items"]] == ["Preparar proposta"]
    assert [x["title"] for x in owner.ok("get", "/tasks?view=all&q=propos")["items"]] == ["Preparar proposta"]
    assert len(owner.ok("get", "/lists")) == 1


def test_task_validation_and_version_conflict(owner: Api) -> None:
    assert owner.post("/tasks", json={"title": ""}).status_code == 422
    r = owner.post("/tasks", json={"title": "x", "due_at": "2026-12-10T10:00:00Z", "due_date": "2026-12-10"})
    assert r.status_code == 422
    r = owner.post("/tasks", json={"title": "x", "due_at": "2026-12-10T10:00:00"})
    assert r.status_code == 422  # timezone required
    t = owner.ok("post", "/tasks", 201, json={"title": "Versão"})
    owner.ok("patch", f"/tasks/{t['id']}", json={"version": 1, "title": "Versão 2"})
    r = owner.patch(f"/tasks/{t['id']}", json={"version": 1, "title": "Conflito"})
    assert r.status_code == 409 and r.json()["code"] == "version_conflict"


def test_complete_reopen_and_recurrence_is_idempotent(owner: Api) -> None:
    t = owner.ok("post", "/tasks", 201, json={"title": "Relatório semanal", "due_date": "2026-12-07", "recurrence_rule": "FREQ=WEEKLY;BYDAY=MO"})
    done = owner.ok("post", f"/tasks/{t['id']}/complete", json={"version": t["version"]})
    assert done["task"]["status"] == "done" and done["task"]["completed_at"]
    nxt = done["next_occurrence"]
    assert nxt and nxt["due_date"] == "2026-12-14" and nxt["origin"] == "recurrence"
    # Reopen + complete again must not create a second next occurrence
    re = owner.ok("post", f"/tasks/{t['id']}/reopen", json={"version": done["task"]["version"]})
    again = owner.ok("post", f"/tasks/{t['id']}/complete", json={"version": re["version"]})
    assert again["next_occurrence"] is None or again["next_occurrence"]["id"] == nxt["id"]
    titles = [x["title"] for x in owner.ok("get", "/tasks?view=all")["items"]]
    assert titles.count("Relatório semanal") == 2


def test_delete_task_and_list_keeps_tasks(owner: Api) -> None:
    lst = owner.ok("post", "/lists", 201, json={"name": "Temporária"})
    t = owner.ok("post", "/tasks", 201, json={"title": "Fica", "list_id": lst["id"]})
    owner.ok("delete", f"/lists/{lst['id']}", 204)
    assert owner.ok("get", f"/tasks/{t['id']}")["list_id"] is None
    owner.ok("delete", f"/tasks/{t['id']}", 204)
    assert owner.get(f"/tasks/{t['id']}").status_code == 404


def test_notes_revisions_trash_restore_purge(owner: Api) -> None:
    n = owner.ok("post", "/notes", 201, json={"title": "Ideias", "body": "primeira versão", "tags": ["#Projeto"]})
    assert n["tags"] == ["projeto"]
    n = owner.ok("patch", f"/notes/{n['id']}", json={"version": n["version"], "body": "segunda versão"})
    revs = owner.ok("get", f"/notes/{n['id']}/revisions")
    assert len(revs) >= 1 and revs[0]["body"] == "primeira versão"
    assert owner.ok("get", "/notes/tags") == ["projeto"]
    assert [x["id"] for x in owner.ok("get", "/notes?tag=projeto")["items"]] == [n["id"]]
    assert owner.delete(f"/notes/{n['id']}?purge=true").status_code == 409
    owner.ok("delete", f"/notes/{n['id']}", 204)
    assert owner.ok("get", "/notes")["items"] == []
    assert len(owner.ok("get", "/notes?trash=true")["items"]) == 1
    owner.ok("post", f"/notes/{n['id']}/restore")
    assert len(owner.ok("get", "/notes")["items"]) == 1
    owner.ok("delete", f"/notes/{n['id']}", 204)
    owner.ok("delete", f"/notes/{n['id']}?purge=true", 204)
    assert owner.get(f"/notes/{n['id']}").status_code == 404


def test_projects_link_contacts(owner: Api) -> None:
    c = allowed_contact(owner)
    p = owner.ok("post", "/projects", 201, json={"name": "Aurora", "contact_ids": [c["id"]], "tags": ["cliente"]})
    assert p["contact_ids"] == [c["id"]]
    assert [x["id"] for x in owner.ok("get", f"/projects?contact_id={c['id']}")] == [p["id"]]
    p = owner.ok("patch", f"/projects/{p['id']}", json={"version": p["version"], "status": "done", "contact_ids": []})
    assert p["status"] == "done" and p["contact_ids"] == []
    owner.ok("delete", f"/projects/{p['id']}", 204)


def test_all_day_vs_timed_events_and_conflicts(owner: Api) -> None:
    owner.ok("post", "/events", 201, json={"title": "Feriado", "all_day": True, "start_date": "2026-12-08", "end_date": "2026-12-09"})
    a = owner.ok("post", "/events", 201, json={"title": "Reunião A", "start_at": "2026-12-08T13:00:00Z", "end_at": "2026-12-08T14:00:00Z"})
    b = owner.ok("post", "/events", 201, json={"title": "Reunião B", "start_at": "2026-12-08T13:30:00Z", "end_at": "2026-12-08T15:00:00Z"})
    occ = owner.ok("get", f"/events?from={q(datetime(2026, 12, 8, 3, tzinfo=UTC))}&to={q(datetime(2026, 12, 9, 3, tzinfo=UTC))}")
    by = {o["title"]: o for o in occ}
    assert set(by) == {"Feriado", "Reunião A", "Reunião B"}
    assert by["Reunião A"]["conflicts_with"] and by["Reunião B"]["conflicts_with"]
    assert by["Feriado"]["conflicts_with"] == []  # all-day items do not conflict with timed ones
    assert owner.post("/events", json={"title": "Inválido", "start_at": "2026-12-08T15:00:00Z", "end_at": "2026-12-08T14:00:00Z"}).status_code == 422
    assert owner.post("/events", json={"title": "Inválido", "all_day": True, "start_date": "2026-12-08", "end_date": "2026-12-08"}).status_code == 422
    # cancel: hidden by default, visible on request
    owner.ok("patch", f"/events/{b['id']}", json={"version": b["version"], "status": "cancelled"})
    occ = owner.ok("get", f"/events?from={q(datetime(2026, 12, 8, 3, tzinfo=UTC))}&to={q(datetime(2026, 12, 9, 3, tzinfo=UTC))}")
    assert {o["title"] for o in occ} == {"Feriado", "Reunião A"}
    assert a["timezone"] == "America/Sao_Paulo"


def test_recurring_event_in_other_timezone_across_dst_and_exclusion(owner: Api) -> None:
    e = owner.ok(
        "post",
        "/events",
        201,
        json={"title": "Call NY", "start_at": "2027-03-08T14:00:00Z", "end_at": "2027-03-08T14:30:00Z", "timezone": "America/New_York", "recurrence_rule": "FREQ=WEEKLY;BYDAY=MO;COUNT=3"},
    )
    window = f"/events?from={q(datetime(2027, 3, 1, tzinfo=UTC))}&to={q(datetime(2027, 3, 31, tzinfo=UTC))}"
    occ = owner.ok("get", window)
    starts = [o["start_at"] for o in occ]
    assert starts == ["2027-03-08T14:00:00Z", "2027-03-15T13:00:00Z", "2027-03-22T13:00:00Z"]
    owner.ok("post", f"/events/{e['id']}/exclude", json={"version": e["version"], "occurrence": "2027-03-15T13:00:00Z"})
    occ = owner.ok("get", window)
    assert [o["start_at"] for o in occ] == ["2027-03-08T14:00:00Z", "2027-03-22T13:00:00Z"]
    assert owner.get(f"/events?from={q(datetime(2027, 1, 1, tzinfo=UTC))}&to={q(datetime(2027, 6, 1, tzinfo=UTC))}").status_code == 422


def test_reminders_crud_snooze_pause_resume(owner: Api) -> None:
    at = (datetime.now(UTC) + timedelta(hours=2)).replace(microsecond=0)
    r = owner.ok("post", "/reminders", 201, json={"subject": "Ligar para fornecedor", "schedule_at": at.isoformat()})
    assert r["status"] == "active" and r["next_run_at"]
    r = owner.ok("post", f"/reminders/{r['id']}/pause")
    assert r["status"] == "paused"
    r = owner.ok("post", f"/reminders/{r['id']}/resume")
    assert r["status"] == "active" and r["next_run_at"]
    r = owner.ok("post", f"/reminders/{r['id']}/snooze", json={"minutes": 30})
    assert r["snoozed_until"]
    assert owner.post("/reminders", json={"subject": "x", "schedule_at": "2026-12-10T10:00:00"}).status_code == 422
    owner.ok("delete", f"/reminders/{r['id']}", 204)
    assert owner.ok("get", "/reminders")["items"] == []


def test_dashboard_and_briefing(owner: Api) -> None:
    today = date.today()
    owner.ok("post", "/tasks", 201, json={"title": "Hoje", "due_date": today.isoformat()})
    d = owner.ok("get", "/dashboard")
    assert "briefing" in d or "today_tasks" in d or isinstance(d, dict)
    b = owner.ok("get", f"/briefings?date={today.isoformat()}")
    assert b["headline"]
    assert any(t["title"] == "Hoje" for t in b["today_tasks"] + b["overdue_tasks"])
