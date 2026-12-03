"""RRULE subset: FREQ=DAILY|WEEKLY|MONTHLY, INTERVAL, BYDAY (weekly), COUNT xor UNTIL.

Occurrences are computed on local wall-clock time in the item's IANA
timezone and converted to UTC, so "every Monday 09:00" stays 09:00 across DST
changes. Monthly rules on day 29-31 skip months without that day (documented
in docs/adr/ADR-003).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from dateutil import rrule as du

from junin.errors import invalid
from junin.timeutil import tz

FREQS = {"DAILY": du.DAILY, "WEEKLY": du.WEEKLY, "MONTHLY": du.MONTHLY}
DAYS = {"MO": du.MO, "TU": du.TU, "WE": du.WE, "TH": du.TH, "FR": du.FR, "SA": du.SA, "SU": du.SU}
MAX_EXPANSION = 1000


def parse(rule: str) -> dict[str, str]:
    parts: dict[str, str] = {}
    for chunk in rule.strip().upper().split(";"):
        if not chunk:
            continue
        key, sep, value = chunk.partition("=")
        if not sep or not value:
            raise invalid("Regra de recorrência malformada.", "invalid_rrule")
        if key in parts:
            raise invalid("Regra de recorrência com parâmetro repetido.", "invalid_rrule")
        parts[key] = value
    allowed = {"FREQ", "INTERVAL", "BYDAY", "COUNT", "UNTIL"}
    if set(parts) - allowed:
        raise invalid("Recorrência suporta apenas FREQ, INTERVAL, BYDAY, COUNT e UNTIL.", "invalid_rrule")
    if parts.get("FREQ") not in FREQS:
        raise invalid("FREQ deve ser DAILY, WEEKLY ou MONTHLY.", "invalid_rrule")
    if "COUNT" in parts and "UNTIL" in parts:
        raise invalid("Use COUNT ou UNTIL, não ambos.", "invalid_rrule")
    if "INTERVAL" in parts and (not parts["INTERVAL"].isdigit() or not 1 <= int(parts["INTERVAL"]) <= 366):
        raise invalid("INTERVAL inválido.", "invalid_rrule")
    if "COUNT" in parts and (not parts["COUNT"].isdigit() or not 1 <= int(parts["COUNT"]) <= 1000):
        raise invalid("COUNT inválido.", "invalid_rrule")
    if "BYDAY" in parts:
        if parts["FREQ"] != "WEEKLY":
            raise invalid("BYDAY é suportado apenas com FREQ=WEEKLY.", "invalid_rrule")
        if any(d not in DAYS for d in parts["BYDAY"].split(",")):
            raise invalid("BYDAY inválido.", "invalid_rrule")
    if "UNTIL" in parts:
        _parse_until(parts["UNTIL"])
    return parts


def normalize(rule: str | None) -> str | None:
    if rule is None or not rule.strip():
        return None
    parts = parse(rule)
    order = ["FREQ", "INTERVAL", "BYDAY", "COUNT", "UNTIL"]
    return ";".join(f"{k}={parts[k]}" for k in order if k in parts)


def _parse_until(value: str) -> datetime:
    try:
        if "T" in value:
            return datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
        d = datetime.strptime(value, "%Y%m%d").date()
        return datetime.combine(d, time(23, 59, 59), tzinfo=UTC)
    except ValueError as exc:
        raise invalid("UNTIL inválido (use AAAAMMDD).", "invalid_rrule") from exc


def _rule(dtstart_local: datetime, rule: str, zone: str) -> du.rrule:
    p = parse(rule)
    kwargs: dict[str, object] = {"dtstart": dtstart_local, "interval": int(p.get("INTERVAL", "1"))}
    if "BYDAY" in p:
        kwargs["byweekday"] = [DAYS[d] for d in p["BYDAY"].split(",")]
    if "COUNT" in p:
        kwargs["count"] = int(p["COUNT"])
    if "UNTIL" in p:
        until_utc = _parse_until(p["UNTIL"])
        kwargs["until"] = until_utc.astimezone(tz(zone)).replace(tzinfo=None)
    return du.rrule(FREQS[p["FREQ"]], **kwargs)  # type: ignore[arg-type]


def _localize(naive: datetime, zone: str) -> datetime:
    return naive.replace(tzinfo=tz(zone)).astimezone(UTC)


def occurrences_between(start_utc: datetime, rule: str | None, zone: str, window_start: datetime, window_end: datetime) -> list[datetime]:
    """UTC occurrences of a timed series overlapping [window_start, window_end)."""
    if not rule:
        return [start_utc] if window_start <= start_utc < window_end else []
    local_start = start_utc.astimezone(tz(zone)).replace(tzinfo=None)
    r = _rule(local_start, rule, zone)
    lo = window_start.astimezone(tz(zone)).replace(tzinfo=None) - timedelta(days=1)
    hi = window_end.astimezone(tz(zone)).replace(tzinfo=None) + timedelta(days=1)
    out = []
    for naive in r.between(lo, hi, inc=True)[:MAX_EXPANSION]:
        u = _localize(naive, zone)
        if window_start <= u < window_end:
            out.append(u)
    return out


def date_occurrences_between(start: date, rule: str | None, window_start: date, window_end: date) -> list[date]:
    if not rule:
        return [start] if window_start <= start < window_end else []
    r = _rule(datetime.combine(start, time()), rule, "UTC")
    lo = datetime.combine(window_start, time())
    hi = datetime.combine(window_end, time()) - timedelta(seconds=1)
    return [d.date() for d in r.between(lo, hi, inc=True)[:MAX_EXPANSION]]


def next_after(start_utc: datetime, rule: str | None, zone: str, after_utc: datetime) -> datetime | None:
    """First occurrence strictly after `after_utc` (UTC), or None when the series ended."""
    if not rule:
        return start_utc if start_utc > after_utc else None
    local_start = start_utc.astimezone(tz(zone)).replace(tzinfo=None)
    r = _rule(local_start, rule, zone)
    after_local = after_utc.astimezone(tz(zone)).replace(tzinfo=None)
    candidate = r.after(after_local, inc=False)
    while candidate is not None:
        u = _localize(candidate, zone)
        if u > after_utc:
            return u
        candidate = r.after(candidate, inc=False)
    return None


def next_date_after(start: date, rule: str, after: date) -> date | None:
    r = _rule(datetime.combine(start, time()), rule, "UTC")
    nxt = r.after(datetime.combine(after, time()), inc=False)
    return nxt.date() if nxt else None
