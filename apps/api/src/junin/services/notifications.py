"""Notification events and per-channel deliveries (in-app, Web Push, Grok webhook).

A notification is unique per (workspace, event_id). Each channel/destination
gets its own delivery row with retries, exponential backoff + jitter and a
dead-letter state, so one channel failing never blocks another.
"""

from __future__ import annotations

import logging
import random
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from junin.config import get_settings
from junin.models import Delivery, Notification, PushSubscription
from junin.services.preferences import BAND_ORDER, get_prefs
from junin.timeutil import in_quiet_hours, quiet_hours_end, utcnow

log = logging.getLogger("junin.notifications")
MAX_ATTEMPTS = 6
GENERIC_PUSH_TITLE = "Junin"
GENERIC_PUSH_BODY = "Junin: você tem uma atualização importante"


def backoff(attempt: int) -> timedelta:
    base = min(3600, 30 * (2 ** max(0, attempt - 1)))
    return timedelta(seconds=base + random.uniform(0, base * 0.3))  # noqa: S311 - retry jitter, not security


def notify(
    db: Session,
    workspace_id: uuid.UUID,
    event_id: str,
    kind: str,
    title: str,
    body: str | None = None,
    priority: str = "moderate",
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    link: str | None = None,
    channels: list[str] | None = None,
    critical: bool = False,
) -> Notification | None:
    """Create a notification and its deliveries. Returns None when event_id already exists."""
    stmt = (
        insert(Notification)
        .values(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            event_id=event_id,
            kind=kind,
            title=title[:200],
            body=body,
            priority=priority,
            entity_type=entity_type,
            entity_id=entity_id,
            link=link,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        .on_conflict_do_nothing(index_elements=["workspace_id", "event_id"])
        .returning(Notification.id)
    )
    new_id = db.execute(stmt).scalar()
    if new_id is None:
        return None
    n = db.get(Notification, new_id)
    assert n is not None
    now = utcnow()
    prefs = get_prefs(db, workspace_id)
    wanted = set(channels or ["in_app", "web_push", "grok"])
    db.add(Delivery(workspace_id=workspace_id, notification_id=n.id, channel="in_app", destination="inbox", status="accepted", attempt=1))
    send_at: datetime = now
    if in_quiet_hours(now, prefs.quiet_start, prefs.quiet_end, prefs.timezone) and not (critical and prefs.critical_exceptions):
        send_at = quiet_hours_end(now, prefs.quiet_start, prefs.quiet_end, prefs.timezone)
    s = get_settings()
    rank = BAND_ORDER.get(priority, 0)
    push_ok = kind != "alert" or rank >= BAND_ORDER[prefs.push_min_band]
    if "web_push" in wanted and s.push_configured and push_ok:
        subs = db.scalars(select(PushSubscription).where(PushSubscription.workspace_id == workspace_id, PushSubscription.revoked_at.is_(None))).all()
        for sub in subs:
            db.add(Delivery(workspace_id=workspace_id, notification_id=n.id, channel="web_push", destination=str(sub.id), next_retry_at=send_at))
    if "grok" in wanted and s.webhook_configured and kind == "alert" and rank >= BAND_ORDER[prefs.grok_min_band]:
        db.add(Delivery(workspace_id=workspace_id, notification_id=n.id, channel="grok", destination="routine", next_retry_at=send_at))
    db.flush()
    return n


def due_deliveries(db: Session, limit: int = 50) -> list[uuid.UUID]:
    now = utcnow()
    rows = db.scalars(
        select(Delivery.id)
        .where(Delivery.status == "pending", Delivery.next_retry_at <= now, (Delivery.lease_until.is_(None)) | (Delivery.lease_until < now))
        .order_by(Delivery.next_retry_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    for did in rows:
        d = db.get(Delivery, did)
        if d is not None:
            d.lease_until = now + timedelta(seconds=120)
    db.commit()
    return list(rows)


def process_delivery(db: Session, delivery_id: uuid.UUID) -> str:
    """Attempt one delivery. Returns final status for this attempt."""
    from junin.integrations import grok_webhook, webpush

    d = db.get(Delivery, delivery_id)
    if d is None or d.status != "pending":
        return "skipped"
    n = db.get(Notification, d.notification_id)
    if n is None:
        d.status = "skipped"
        db.commit()
        return "skipped"
    d.attempt += 1
    outcome: str
    code: str | None = None
    ref: str | None = None
    if d.channel == "web_push":
        sub = db.get(PushSubscription, uuid.UUID(d.destination))
        if sub is None or sub.revoked_at is not None:
            outcome, code = "skipped", "subscription_gone"
        else:
            outcome, code = webpush.send(db, sub, n)
    elif d.channel == "grok":
        outcome, code, ref = grok_webhook.send(n)
    else:
        outcome = "accepted"
    if outcome == "retry" and d.attempt < MAX_ATTEMPTS:
        d.next_retry_at = utcnow() + backoff(d.attempt)
    elif outcome == "retry":
        outcome = "dead"
    if outcome != "retry":
        d.status = outcome
    d.last_error_code = code
    d.provider_ref = ref
    d.lease_until = None
    db.commit()
    log.info("delivery_attempt", extra={"delivery_id": str(d.id), "channel": d.channel, "status": d.status, "code": code})
    return d.status
