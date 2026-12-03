"""Celery workers: process outbox jobs and deliveries; beat triggers a redundant scheduler tick."""

from __future__ import annotations

import uuid

from celery import Celery

from junin.config import get_settings
from junin.logging_setup import configure_logging

configure_logging()
settings = get_settings()

app = Celery("junin", broker=settings.redis_url, include=["junin.worker.celery_app"])
app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
    beat_schedule={
        "scheduler-tick": {"task": "junin.tick", "schedule": 30.0},
        # Off the scheduler tick on purpose: embedding calls must never delay reminders.
        "semantic-index": {"task": "junin.semantic_index", "schedule": 120.0},
    },
)


@app.task(name="junin.process_outbox")
def process_outbox(outbox_id: str) -> str:
    from junin.db import new_session
    from junin.services import outbox

    db = new_session()
    try:
        return outbox.process(db, uuid.UUID(outbox_id))
    finally:
        db.close()


@app.task(name="junin.deliver")
def deliver(delivery_id: str) -> str:
    from junin.db import new_session
    from junin.services.notifications import process_delivery

    db = new_session()
    try:
        return process_delivery(db, uuid.UUID(delivery_id))
    finally:
        db.close()


@app.task(name="junin.tick")
def tick() -> dict[str, int]:
    from junin.db import new_session
    from junin.worker.scheduler import tick as run_tick

    db = new_session()
    try:
        return run_tick(db)
    finally:
        db.close()


@app.task(name="junin.semantic_index")
def semantic_index() -> dict[str, int]:
    from junin.db import new_session
    from junin.services.semantic import run_indexer

    db = new_session()
    try:
        return run_indexer(db)
    finally:
        db.close()


def publish_outbox(outbox_id: uuid.UUID) -> None:
    process_outbox.apply_async(args=[str(outbox_id)], retry=False)


def publish_delivery(delivery_id: uuid.UUID) -> None:
    deliver.apply_async(args=[str(delivery_id)], retry=False)
