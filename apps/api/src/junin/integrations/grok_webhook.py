"""Grok Bot routine webhook trigger.

Only `{event_id, alert_id, priority, occurred_at}` is sent: no conversation
content. The Bot fetches context through the authenticated MCP server.
A 2xx means "request accepted", never "user notified".
"""

from __future__ import annotations

import ipaddress
import logging
import socket
from urllib.parse import urlparse

import httpx

from junin.config import get_settings
from junin.models import Notification

log = logging.getLogger("junin.grok_webhook")


class UnsafeDestination(Exception):
    pass


def check_destination(url: str) -> None:
    s = get_settings()
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not host or host not in s.webhook_hosts:
        raise UnsafeDestination("host_not_allowed")
    if parsed.scheme != "https":
        if s.is_production or parsed.scheme != "http":
            raise UnsafeDestination("https_required")
        return  # dev/test only: controlled local HTTP server in allowlist
    if s.is_production:
        for info in socket.getaddrinfo(host, parsed.port or 443, proto=socket.IPPROTO_TCP):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                raise UnsafeDestination("private_address")


def build_payload(n: Notification) -> dict[str, str]:
    return {
        "event_id": n.event_id,
        "alert_id": str(n.entity_id) if n.entity_id else "",
        "priority": n.priority,
        "occurred_at": n.created_at.isoformat(),
    }


def send(n: Notification, transport: httpx.BaseTransport | None = None) -> tuple[str, str | None, str | None]:
    s = get_settings()
    if not s.webhook_configured:
        return "skipped", "webhook_disabled", None
    try:
        check_destination(s.grok_webhook_url)
    except UnsafeDestination as exc:
        return "failed", str(exc), None
    try:
        with httpx.Client(timeout=10.0, follow_redirects=False, transport=transport) as client:
            resp = client.post(
                s.grok_webhook_url,
                json=build_payload(n),
                headers={"Authorization": f"Bearer {s.grok_webhook_token}", "Idempotency-Key": n.event_id},
            )
    except httpx.HTTPError as exc:
        return "retry", f"network_{type(exc).__name__}"[:60], None
    code = resp.status_code
    if 200 <= code < 300:
        return "accepted", None, resp.headers.get("x-request-id")
    if code in (401, 403):
        return "failed", f"config_{code}", None
    if code == 429 or code >= 500:
        return "retry", f"http_{code}", None
    if 300 <= code < 400:
        return "failed", "redirect_refused", None
    return "failed", f"http_{code}", None
