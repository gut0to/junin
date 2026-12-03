"""Structured JSON logs containing only IDs, codes and latencies (never content)."""

from __future__ import annotations

import json
import logging
import sys

from junin.config import get_settings

_SAFE_EXTRA = {
    "request_id",
    "status",
    "code",
    "latency_ms",
    "path",
    "method",
    "outbox_id",
    "delivery_id",
    "channel",
    "type",
    "error_type",
    "workspace_id",
    "count",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }
        for key in _SAFE_EXTRA:
            if key in record.__dict__:
                payload[key] = record.__dict__[key]
        return json.dumps(payload, ensure_ascii=False, default=str)


_configured = False


def configure_logging() -> None:
    global _configured
    if _configured:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(get_settings().log_level)
    for noisy in ("uvicorn.access", "httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    _configured = True
