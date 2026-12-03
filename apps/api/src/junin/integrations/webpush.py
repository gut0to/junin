"""Web Push (VAPID) sender. Payload is deliberately generic (no content on lockscreen)."""

from __future__ import annotations

import json
import logging

from pywebpush import WebPushException, webpush
from sqlalchemy.orm import Session

from junin.config import get_settings
from junin.models import Notification, PushSubscription
from junin.security.crypto import decrypt
from junin.timeutil import utcnow

log = logging.getLogger("junin.webpush")


def payload_for(n: Notification) -> str:
    from junin.services.notifications import GENERIC_PUSH_BODY, GENERIC_PUSH_TITLE

    return json.dumps({"title": GENERIC_PUSH_TITLE, "body": GENERIC_PUSH_BODY, "event_id": n.event_id, "url": n.link or "/inbox"})


def send(db: Session, sub: PushSubscription, n: Notification) -> tuple[str, str | None]:
    s = get_settings()
    aad = f"{sub.workspace_id}:push"
    info = {
        "endpoint": decrypt(sub.endpoint_enc, aad),
        "keys": {"p256dh": decrypt(sub.p256dh_enc, aad), "auth": decrypt(sub.auth_enc, aad)},
    }
    try:
        resp = webpush(
            subscription_info=info,
            data=payload_for(n),
            vapid_private_key=s.vapid_private_key,
            vapid_claims={"sub": s.vapid_subject},
            ttl=3600,
            timeout=10,
        )
        sub.last_success_at = utcnow()
        log.info("push_sent", extra={"status": getattr(resp, "status_code", None)})
        return "accepted", None
    except WebPushException as exc:
        status = exc.response.status_code if exc.response is not None else None
        if status in (404, 410):
            sub.revoked_at = utcnow()
            return "skipped", "subscription_expired"
        if status in (400, 401, 403, 413):
            return "failed", f"push_{status}"
        return "retry", f"push_{status or 'network'}"
    except Exception as exc:  # noqa: BLE001
        return "retry", f"push_{type(exc).__name__}"[:60]
