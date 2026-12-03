from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def utcnow() -> datetime:
    return datetime.now(UTC)


def tz(name: str | None, default: str = "America/Sao_Paulo") -> ZoneInfo:
    try:
        return ZoneInfo(name or default)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(default)


def valid_timezone(name: str) -> bool:
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return False


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        raise ValueError("datetime sem fuso horário")
    return dt.astimezone(UTC)


def local_date(dt: datetime, zone: str) -> date:
    return dt.astimezone(tz(zone)).date()


def local_day_bounds(day: date, zone: str) -> tuple[datetime, datetime]:
    z = tz(zone)
    start = datetime.combine(day, time.min, tzinfo=z)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=z)
    return start.astimezone(UTC), end.astimezone(UTC)


def hm(value: str) -> time:
    hour, minute = value.split(":")[:2]
    return time(int(hour), int(minute))


def at_local(day: date, hhmm: str, zone: str) -> datetime:
    hour, minute = (int(x) for x in hhmm.split(":"))
    return datetime.combine(day, time(hour, minute), tzinfo=tz(zone)).astimezone(UTC)


def in_quiet_hours(moment: datetime, start: str, end: str, zone: str) -> bool:
    local = moment.astimezone(tz(zone)).time()
    s = hm(start)
    e = hm(end)
    if s == e:
        return False
    if s < e:
        return s <= local < e
    return local >= s or local < e


def quiet_hours_end(moment: datetime, start: str, end: str, zone: str) -> datetime:
    """Next instant after `moment` when quiet hours end (moment assumed inside them)."""
    z = tz(zone)
    local = moment.astimezone(z)
    e = hm(end)
    candidate = datetime.combine(local.date(), e, tzinfo=z)
    if candidate <= local:
        candidate = datetime.combine(local.date() + timedelta(days=1), e, tzinfo=z)
    return candidate.astimezone(UTC)
