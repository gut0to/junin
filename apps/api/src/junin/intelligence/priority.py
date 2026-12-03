"""Deterministic priority score (0-100), calibrated later with feedback.

base category 0-35 + confirmed deadline 0-30 + assumed obligation 0-20
+ contact priority 0-10 + escalation/reiteration 0-5.
Upper case, the word "pagamento" or a VIP flag alone never raise a band.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time

from junin.timeutil import tz

BASE = {
    "collection": 30,
    "deadline": 28,
    "request": 22,
    "promise": 20,
    "meeting": 18,
    "cancellation": 16,
    "follow_up": 14,
    "resolution": 8,
    "confirmation": 8,
    "other": 5,
    "casual": 0,
}


def deadline_points(now: datetime, due_at: datetime | None, due_date: date | None, zone: str) -> int:
    if due_at is None and due_date is None:
        return 0
    target = due_at or datetime.combine(due_date, time(23, 59, 59), tzinfo=tz(zone)).astimezone(UTC)  # type: ignore[arg-type]
    hours = (target - now).total_seconds() / 3600
    if hours < 0:
        return 30
    if hours <= 24:
        return 28
    if hours <= 48:
        return 24
    if hours <= 24 * 7:
        return 15
    return 6


def obligation_points(actor: str, speech_act: str, category: str) -> int:
    if actor == "owner" and speech_act == "promise":
        return 20
    if actor == "owner" and category in ("collection", "request", "deadline"):
        return 10
    if actor == "owner" and category == "meeting" and speech_act in ("proposal", "request"):
        return 10  # someone proposed a meeting and is waiting for the owner's answer
    if actor == "contact" and category in ("promise", "follow_up"):
        return 5
    return 0


def score(
    category: str,
    actor: str,
    speech_act: str,
    now: datetime,
    due_at: datetime | None,
    due_date: date | None,
    zone: str,
    contact_priority: int = 0,
    occurrences: int = 1,
) -> int:
    total = BASE.get(category, 5)
    total += deadline_points(now, due_at, due_date, zone)
    total += obligation_points(actor, speech_act, category)
    total += max(0, min(10, contact_priority))
    total += min(5, max(0, occurrences - 1) * 3)
    return max(0, min(100, total))
