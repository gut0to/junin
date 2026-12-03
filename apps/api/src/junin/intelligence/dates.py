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
NUM_WORDS = {
    "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
    "nove": 9, "dez": 10, "onze": 11, "doze": 12, "quinze": 15, "vinte": 20, "trinta": 30, "quarenta": 40, "meia": 0,
}  # fmt: skip
# "daqui 3 horas", "daqui a 20 minutos", "em 2 dias", "dentro de uma hora", "daqui meia hora", "em 1h"
REL_RE = re.compile(r"\b(?:daqui(?:\s+a)?|dentro\s+de|em|apos)\s+(\d{1,3}|" + "|".join(NUM_WORDS) + r")\s*(minutos?|mins?|horas?|h|dias?|semanas?)\b")
LIMITS = {"min": 24 * 60, "h": 240, "d": 365, "w": 52}


@dataclass
class Deadline:
    text: str | None
    on_date: date | None
    at: datetime | None
    vague: bool = False


def _next_weekday(ref: date, wd: int) -> date:
    delta = (wd - ref.weekday()) % 7
    return ref + timedelta(days=delta or 7)


def _relative(m: re.Match[str]) -> tuple[str, int] | None:
    """Unit ('min'|'h'|'d'|'w') and amount of a REL_RE match; "meia hora" is 30 minutes."""
    raw, unit_word = m.group(1), m.group(2)
    n = int(raw) if raw.isdigit() else NUM_WORDS[raw]
    unit = "min" if unit_word.startswith("min") else "h" if unit_word.startswith("h") else "d" if unit_word.startswith("d") else "w"
    if raw == "meia":
        if unit != "h":
            return None
        unit, n = "min", 30
    if not 0 < n <= LIMITS[unit]:
        return None
    return unit, n


def extract(norm: str, ref_utc: datetime, zone: str) -> Deadline:
    z = tz(zone)
    ref_local = ref_utc.astimezone(z)
    ref = ref_local.date()
    found_date: date | None = None
    text_parts: list[str] = []

    if (m := REL_RE.search(norm)) and (rel := _relative(m)):
        unit, n = rel
        if unit in ("min", "h"):
            delta = timedelta(minutes=n) if unit == "min" else timedelta(hours=n)
            return Deadline(text=m.group(0), on_date=None, at=(ref_utc + delta).replace(second=0, microsecond=0))
        found_date = ref + timedelta(days=n if unit == "d" else 7 * n)
        text_parts.append(m.group(0))
        norm = norm.replace(m.group(0), " ")

    if found_date is not None:
        pass
    elif m := re.search(r"\bdepois de amanha\b", norm):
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
