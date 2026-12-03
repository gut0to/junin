"""ADR-010 — automatic task + reminder from monitored chats, and their limits."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select

from junin.db import session_scope
from junin.models import AuditEvent, Obligation, Reminder, Task
from junin.services.auto_actions import reminder_time
from tests.conftest import Api, allowed_contact, analyze_pending
from tests.test_intelligence import say


@pytest.fixture
def ws(owner: Api) -> uuid.UUID:
    allowed_contact(owner)
    assert owner.workspace_id
    return owner.workspace_id


def auto_on(api: Api) -> None:
    v = api.ok("get", "/settings/runtime")
    api.ok("patch", "/settings/runtime", json={"version": v["version"], "auto_actions": True})


def counts() -> tuple[int, int]:
    with session_scope() as db:
        return (db.scalar(select(func.count()).select_from(Task)) or 0, db.scalar(select(func.count()).select_from(Reminder)) or 0)


def test_off_by_default_nothing_is_created(owner: Api, ws: uuid.UUID) -> None:
    say(ws, "Cadê o pagamento da parcela A? Preciso até amanhã.")
    analyze_pending()
    assert counts() == (0, 0)


def test_owner_commitment_with_date_becomes_task_and_reminder(owner: Api, ws: uuid.UUID) -> None:
    auto_on(owner)
    say(ws, "Cadê o pagamento da parcela A? Preciso até amanhã.")
    analyze_pending()
    with session_scope() as db:
        o = db.scalars(select(Obligation)).one()
        t = db.scalars(select(Task)).one()
        r = db.scalars(select(Reminder)).one()
        assert o.actor == "owner"
        assert t.obligation_id == o.id and t.origin == "inferred" and t.contact_id == o.contact_id
        assert (t.due_at, t.due_date) == (o.due_at, None if o.due_at else o.due_date)
        assert r.task_id == t.id and r.status == "active" and r.next_run_at is not None
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action == "auto_action.created")) == 1
    # The same topic again does not duplicate anything.
    say(ws, "Ainda aguardando a parcela A, preciso até amanhã.", minutes_ago=0)
    analyze_pending()
    assert counts() == (1, 1)


def test_vague_or_contact_side_items_are_left_for_review(owner: Api, ws: uuid.UUID) -> None:
    auto_on(owner)
    say(ws, "Cadê o pagamento da parcela A?")  # no date: not enough to act alone
    say(ws, "Eu te retorno sexta-feira sobre o orçamento.", minutes_ago=0)  # the contact's promise
    analyze_pending()
    assert counts() == (0, 0)
    with session_scope() as db:
        assert (db.scalar(select(func.count()).select_from(Obligation)) or 0) >= 1


def test_owner_edit_stops_automatic_sync(owner: Api, ws: uuid.UUID) -> None:
    auto_on(owner)
    say(ws, "Cadê o pagamento da parcela A? Preciso até amanhã.")
    analyze_pending()
    with session_scope() as db:
        t = db.scalars(select(Task)).one()
    owner.ok("patch", f"/tasks/{t.id}", json={"version": t.version, "title": "Pagar parcela A (ajustado)"})
    with session_scope() as db:
        o = db.scalars(select(Obligation)).one()
        o.due_date, o.due_at = date.today() + timedelta(days=9), None
        from junin.models import Contact
        from junin.services import auto_actions

        c = db.get(Contact, o.contact_id)
        assert c is not None
        assert auto_actions.apply(db, c, o, "America/Sao_Paulo") is None
        t2 = db.get(Task, t.id)
        assert t2 is not None and t2.title == "Pagar parcela A (ajustado)"


def test_untouched_task_follows_new_date(owner: Api, ws: uuid.UUID) -> None:
    auto_on(owner)
    say(ws, "Cadê o pagamento da parcela A? Preciso até amanhã.")
    analyze_pending()
    new = date.today() + timedelta(days=12)
    with session_scope() as db:
        from junin.models import Contact
        from junin.services import auto_actions

        o = db.scalars(select(Obligation)).one()
        o.due_date, o.due_at = new, None
        c = db.get(Contact, o.contact_id)
        assert c is not None
        assert auto_actions.apply(db, c, o, "America/Sao_Paulo") == "updated"
    with session_scope() as db:
        t = db.scalars(select(Task)).one()
        r = db.scalars(select(Reminder)).one()
        assert t.due_date == new and t.due_at is None
        assert r.schedule_at.astimezone(UTC).date() == new and r.next_run_at == r.schedule_at


def test_reminder_time_rules() -> None:
    now = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)  # 12:00 in São Paulo
    o = Obligation(due_at=now + timedelta(hours=5))
    assert reminder_time(o, "America/Sao_Paulo", now) == now + timedelta(hours=4)
    o = Obligation(due_at=now + timedelta(minutes=30))
    assert reminder_time(o, "America/Sao_Paulo", now) == now + timedelta(minutes=1)
    o = Obligation(due_at=now - timedelta(minutes=1))
    assert reminder_time(o, "America/Sao_Paulo", now) is None
    o = Obligation(due_date=date(2026, 12, 4))
    assert reminder_time(o, "America/Sao_Paulo", now) == datetime(2026, 12, 4, 12, 0, tzinfo=UTC)  # 09:00 local
    o = Obligation(due_date=date(2026, 12, 3))  # today, 09:00 already passed
    assert reminder_time(o, "America/Sao_Paulo", now) == now + timedelta(minutes=10)
    o = Obligation(due_date=date(2026, 12, 2))
    assert reminder_time(o, "America/Sao_Paulo", now) is None
