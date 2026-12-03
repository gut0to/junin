"""Rules mode understands everyday phrasing for reminders and tasks (no AI key needed)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from junin.intelligence import dates
from junin.intelligence.text import normalize
from junin.modules import chat
from junin.timeutil import tz, utcnow
from tests.conftest import Api

SP = "America/Sao_Paulo"
NOW = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)  # 12:00 in São Paulo, a Thursday


@pytest.mark.parametrize(
    ("text", "delta"),
    [
        ("daqui 3 horas", timedelta(hours=3)),
        ("daqui a 20 minutos", timedelta(minutes=20)),
        ("em 1h", timedelta(hours=1)),
        ("dentro de uma hora", timedelta(hours=1)),
        ("daqui meia hora", timedelta(minutes=30)),
        ("em duas horas", timedelta(hours=2)),
    ],
)
def test_relative_times(text: str, delta: timedelta) -> None:
    assert dates.extract(normalize(text), NOW, SP).at == NOW + delta


@pytest.mark.parametrize(
    ("text", "expect_date", "expect_local"),
    [("daqui 2 dias", date(2026, 12, 5), None), ("em 1 semana", date(2026, 12, 10), None), ("daqui 2 dias as 10h", date(2026, 12, 5), "10:00")],
)
def test_relative_days(text: str, expect_date: date, expect_local: str | None) -> None:
    dl = dates.extract(normalize(text), NOW, SP)
    if expect_local:
        assert dl.at is not None and dl.at.astimezone(tz(SP)).strftime("%H:%M") == expect_local and dl.at.astimezone(tz(SP)).date() == expect_date
    else:
        assert dl.on_date == expect_date and dl.at is None


@pytest.mark.parametrize("text", ["daqui a pouco", "em 0 horas", "daqui 999 horas", "em breve"])
def test_relative_nonsense_gives_no_deadline(text: str) -> None:
    dl = dates.extract(normalize(text), NOW, SP)
    assert dl.at is None and dl.on_date is None


@pytest.mark.parametrize(
    ("text", "subject", "local"),
    [
        ("Marque um lembreta para daqui 3 horas, sobre fazer a janta.", "Fazer a janta", "03/12 15:00"),
        ("me lembra de ligar para o João amanhã às 9h", "Ligar para o João", "04/12 09:00"),
        ("Me lembra daqui 20 minutos de tirar o bolo do forno", "Tirar o bolo do forno", "03/12 12:20"),
        ("crie um lembrete pra amanhã de manhã: pagar o boleto", "Pagar o boleto", "04/12 09:00"),
        ("bota um alarme às 18h pra buscar as crianças", "Buscar as crianças", "03/12 18:00"),
        ("me avisa em meia hora de desligar o forno", "Desligar o forno", "03/12 12:30"),
        ("pode criar um lembrete sobre o dentista daqui 2 dias?", "Dentista", "05/12 09:00"),
        ("lembrete às 11h tomar remédio", "Tomar remédio", "04/12 11:00"),
    ],
)
def test_reminder_phrases(text: str, subject: str, local: str) -> None:
    norm = normalize(text).rstrip(" .!?")
    m = chat.REMINDER_RE.match(norm)
    assert m, text
    original = chat._tail(text, m.group(1))
    at, _ = chat._reminder_when(normalize(original), NOW, SP)
    assert at is not None and at.astimezone(tz(SP)).strftime("%d/%m %H:%M") == local
    assert chat._clean_subject(original) == subject


@pytest.mark.parametrize(
    ("text", "title"),
    [("Crie uma tarefa de revisar a proposta sexta", "Revisar a proposta"), ("adiciona tarefa comprar pão", "Comprar pão"), ("tarefa: revisar proposta amanhã", "Revisar proposta")],
)
def test_task_phrases(text: str, title: str) -> None:
    m = chat.TASK_RE.match(normalize(text).rstrip(" .!?"))
    assert m
    assert chat._clean_subject(chat._tail(text, m.group(1))) == title


def test_exact_phrase_from_the_field_proposes_a_reminder(owner: Api) -> None:
    before = utcnow()
    r = owner.ok("post", "/chat/messages", json={"content": "Marque um lembreta para daqui 3 horas, sobre fazer a janta."})
    assert r["engine"] == "rules"
    [action] = r["actions"]
    assert action["tool"] == "create_reminder" and action["status"] == "pending"
    assert action["args"]["subject"] == "Fazer a janta"
    at = datetime.fromisoformat(action["args"]["schedule"])
    assert before + timedelta(hours=3) - timedelta(minutes=1) <= at <= utcnow() + timedelta(hours=3)
    done = owner.ok("post", f"/chat/actions/{action['id']}/confirm")
    assert done["status"] == "executed"
    assert [x["subject"] for x in owner.ok("get", "/reminders")["items"]] == ["Fazer a janta"]


def test_reminder_without_time_asks_when_and_memory_phrase_is_not_a_reminder(owner: Api) -> None:
    r = owner.ok("post", "/chat/messages", json={"content": "lembrete pagar a conta de luz"})
    assert r["actions"] == [] and "Quando devo lembrar de “Pagar a conta de luz”" in r["messages"][-1]["content"]
    r = owner.ok("post", "/chat/messages", json={"content": "lembre que a Ana prefere reuniões de manhã"})
    assert r["actions"] == [] and "memória" in r["messages"][-1]["content"]
