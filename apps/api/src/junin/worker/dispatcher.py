"""Dispatcher/reconciler loop (own process, independent from Celery beat).

Publishes outbox rows and due deliveries to Redis, returns stuck work to
pending and runs the scheduler tick directly against Postgres, so reminders
and recovery keep working even when the broker is down.
"""

from __future__ import annotations

import logging
import signal
import time

from junin.db import new_session
from junin.models import JobRun
from junin.services import outbox
from junin.services.notifications import due_deliveries
from junin.timeutil import utcnow

log = logging.getLogger("junin.dispatcher")
_running = True


def _stop(*_: object) -> None:
    global _running
    _running = False


def run_forever(interval: float = 2.0) -> None:
    from junin.worker.celery_app import publish_delivery, publish_outbox
    from junin.worker.scheduler import tick

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    last_slow = 0.0
    log.info("dispatcher_started")
    while _running:
        db = new_session()
        try:
            outbox.dispatch(db, publish_outbox)
            if time.monotonic() - last_slow > 15:
                outbox.reconcile(db)
                tick(db)
                last_slow = time.monotonic()
            for did in due_deliveries(db):
                try:
                    publish_delivery(did)
                except Exception:  # noqa: BLE001 - lease expires and it is retried later
                    break
            row = db.get(JobRun, "dispatcher") or JobRun(name="dispatcher", runs=0)
            row.last_started_at = row.last_finished_at = utcnow()
            row.last_status = "ok"
            row.runs = (row.runs or 0) + 1
            db.merge(row)
            db.commit()
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            log.warning("dispatcher_iteration_failed", extra={"code": type(exc).__name__})
        finally:
            db.close()
        time.sleep(interval)
    log.info("dispatcher_stopped")
