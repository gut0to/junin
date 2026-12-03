from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from junin.models import AuditEvent

# Keys allowed in audit metadata: identifiers, counts and codes only, never content.
_ALLOWED_META = {"count", "scope", "channel", "status", "code", "kind", "source", "reason", "tool", "batch_id", "contact_id", "token_id", "ip_hash"}


def audit(
    db: Session,
    workspace_id: uuid.UUID | None,
    actor: str,
    action: str,
    entity_type: str | None = None,
    entity_id: Any = None,
    outcome: str = "ok",
    **meta: Any,
) -> None:
    clean = {k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in meta.items() if k in _ALLOWED_META}
    db.add(
        AuditEvent(
            workspace_id=workspace_id,
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            outcome=outcome,
            meta=clean,
        )
    )
