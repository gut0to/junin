"""pt-BR relative date/time extraction anchored on the message timestamp.

Only unambiguous expressions produce a deadline. Vague terms ("logo",
"semana que vem", "em breve") return no deadline instead of inventing one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from junin.timeutil import tz

WEEKDAYS = {
    "segunda": 0,
    "terca": 1,
    "quarta": 2,
    "quinta": 3,
    "sexta": 4,
    "sabado": 5,
    "domingo": 6,
}
VAGUE = re.compile(r"\b(logo|em breve|semana que vem|proxima semana|mais tarde|depois|qualquer dia|assim que (der|puder)|quando puder|o quanto antes|asap)\b")
TIME_RE = re.compile(r"\b(?:as\s+|a\s+partir\s+das\s+)?([01]?\d|2[0-3])(?:\s*(?:h|:)\s*([0-5]\d)?|\s*horas)\b")
DMY_RE = re.compile(r"\b([0-3]?\d)/([01]?\d)(?:/(\d{2,4}))?\b")
DIA_RE = re.compile(r"\bdia\s+([0-3]?\d)\b")


@dataclass
class Deadline:
    text: str | None
    on_date: date | None
    at: datetime | None
    vague: bool = False


def _next_weekday(ref: date, wd: int) -> date:
    delta = (wd - ref.weekday()) % 7
    return ref + timedelta(days=delta or 7)


def extract(norm: str, ref_utc: datetime, zone: str) -> Deadline:
    z = tz(zone)
    ref_local = ref_utc.astimezone(z)
    ref = ref_local.date()
    found_date: date | None = None
    text_parts: list[str] = []

    if m := re.search(r"\bdepois de amanha\b", norm):
        found_date = ref + timedelta(days=2)
        text_parts.append(m.group(0))
    elif m := re.search(r"\bamanha\b", norm):
        found_date = ref + timedelta(days=1)
        text_parts.append(m.group(0))
    elif m := re.search(r"\bhoje\b", norm):
        found_date = ref
        text_parts.append(m.group(0))
    else:
        for name, wd in WEEKDAYS.items():
            if m := re.search(rf"\b{name}(?:-feira| feira)?\b", norm):
                found_date = _next_weekday(ref, wd)
                text_parts.append(m.group(0))
                break
    if found_date is None and (m := DMY_RE.search(norm)):
        d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
        year = (int(y) + 2000 if len(y) == 2 else int(y)) if y else ref.year
        try:
            candidate = date(year, mo, d)
            if not y and candidate < ref - timedelta(days=30):
                candidate = date(year + 1, mo, d)
            found_date = candidate
            text_parts.append(m.group(0))
        except ValueError:
            pass
    if found_date is None and (m := DIA_RE.search(norm)):
        d = int(m.group(1))
        try:
            candidate = date(ref.year, ref.month, d)
            if candidate < ref:
                month = ref.month % 12 + 1
                candidate = date(ref.year + (1 if month == 1 else 0), month, d)
            found_date = candidate
            text_parts.append(m.group(0))
        except ValueError:
            pass

    at: datetime | None = None
    tm = TIME_RE.search(norm)
    if tm and found_date is not None:
        hour = int(tm.group(1))
        minute = int(tm.group(2) or 0)
        at = datetime.combine(found_date, time(hour, minute), tzinfo=z).astimezone(UTC)
        text_parts.append(tm.group(0).strip())

    if found_date is None:
        vague = bool(VAGUE.search(norm))
        return Deadline(text=None, on_date=None, at=None, vague=vague)
    return Deadline(text=" ".join(text_parts)[:200], on_date=None if at else found_date, at=at)
