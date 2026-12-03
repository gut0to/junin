from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.orm import Session

from junin.api.deps import clamp_limit, decode_cursor, encode_cursor
from junin.errors import AppError, conflict, not_found


def get_owned[T](db: Session, model: type[T], ident: uuid.UUID | str | None, workspace_id: uuid.UUID, what: str = "Item") -> T:
    """Fetch an entity only if it belongs to the workspace; otherwise a safe 404."""
    if ident is None:
        raise not_found(what)
    try:
        uid = ident if isinstance(ident, uuid.UUID) else uuid.UUID(str(ident))
    except ValueError:
        raise not_found(what) from None
    obj: T | None = db.scalar(select(model).where(model.id == uid, model.workspace_id == workspace_id))  # type: ignore[attr-defined,arg-type]
    if obj is None:
        raise not_found(what)
    return obj


def check_version(obj: Any, version: int | None) -> None:
    if version is None or obj.version != version:
        raise conflict()
    obj.version += 1


def paginate(
    db: Session,
    stmt: Select[Any],
    sort_col: Any,
    id_col: Any,
    cursor: str | None,
    limit: int | None,
    desc: bool = True,
) -> tuple[list[Any], str | None]:
    n = clamp_limit(limit)
    decoded = decode_cursor(cursor)
    if decoded is not None:
        value, ident = decoded
        value = _coerce(sort_col, value)
        if desc:
            stmt = stmt.where(or_(sort_col < value, and_(sort_col == value, id_col < ident)))
        else:
            stmt = stmt.where(or_(sort_col > value, and_(sort_col == value, id_col > ident)))
    order = (sort_col.desc(), id_col.desc()) if desc else (sort_col.asc(), id_col.asc())
    rows = list(db.scalars(stmt.order_by(*order).limit(n + 1)))
    next_cursor = None
    if len(rows) > n:
        rows = rows[:n]
        last = rows[-1]
        next_cursor = encode_cursor(_value(last, sort_col), last.id)
    return rows, next_cursor


def _coerce(col: Any, value: Any) -> Any:
    """Cursor values travel as JSON; restore the column's Python type before binding."""
    if value is None:
        return None
    try:
        py = col.type.python_type
    except (AttributeError, NotImplementedError):
        return value
    try:
        if py is datetime and isinstance(value, str):
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None:
                raise ValueError("naive")
            return parsed
        if py is date and isinstance(value, str):
            return date.fromisoformat(value)
        if py in (int, float) and not isinstance(value, (int, float)):
            return py(value)
    except (TypeError, ValueError) as exc:
        raise AppError(422, "invalid_cursor", "Cursor inválido.") from exc
    return value


def _value(obj: Any, col: Any) -> Any:
    key = getattr(col, "key", None) or getattr(col, "name", None)
    return getattr(obj, key) if key and hasattr(obj, key) else None


def clean_tags(tags: list[str] | None) -> list[str]:
    seen: list[str] = []
    for t in tags or []:
        t = t.strip().lower().lstrip("#")[:40]
        if t and t not in seen:
            seen.append(t)
    return seen[:20]
