"""Consented import: CSV/JSON/TXT notes and WhatsApp TXT exports (R12).

Flow: upload -> preview (parse, validate, detect duplicates; nothing applied)
-> commit (single transaction, all-or-nothing or explicit partial) -> optional
rollback of objects created by the batch and not edited since. The raw file is
never stored: only normalized rows (encrypted) until commit, then purged.
"""

from __future__ import annotations

import csv
import io
import json
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from junin import recurrence
from junin.api.deps import ctx_dep, db_dep, limit
from junin.errors import AppError, invalid
from junin.models import CalendarEvent, Contact, ImportBatch, ImportRow, Message, Note, Reminder, Task, TaskList
from junin.modules.events import EventIn, create_event
from junin.modules.notes import NoteIn, create_note
from junin.modules.reminders import ReminderIn, create_reminder
from junin.modules.tasks import TaskIn, create_task
from junin.security.crypto import decrypt, encrypt, sha256_hex
from junin.services.audit import audit
from junin.services.auth import Ctx
from junin.services.common import get_owned
from junin.services.ingest import ingest_envelope
from junin.timeutil import tz, utcnow, valid_timezone

router = APIRouter(tags=["imports"])
MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 10_000
FIELDS = ["external_id", "type", "list", "title", "body", "due_date", "due_at", "priority", "status", "recurrence", "remind_at", "tags", "start_at", "end_at", "start_date", "end_date", "location"]
ALIASES = {
    "titulo": "title",
    "título": "title",
    "nome": "title",
    "tarefa": "title",
    "lista": "list",
    "descricao": "body",
    "descrição": "body",
    "corpo": "body",
    "texto": "body",
    "nota": "body",
    "prazo": "due_date",
    "vencimento": "due_date",
    "data": "due_date",
    "prazo_hora": "due_at",
    "prioridade": "priority",
    "situacao": "status",
    "situação": "status",
    "recorrencia": "recurrence",
    "recorrência": "recurrence",
    "lembrete": "remind_at",
    "etiquetas": "tags",
    "tipo": "type",
    "id": "external_id",
    "inicio": "start_at",
    "início": "start_at",
    "fim": "end_at",
    "local": "location",
}
PRIORITY_MAP = {
    "low": "low",
    "baixa": "low",
    "normal": "normal",
    "media": "normal",
    "média": "normal",
    "medium": "normal",
    "high": "high",
    "alta": "high",
    "urgent": "urgent",
    "urgente": "urgent",
    "": "normal",
}
STATUS_MAP = {
    "open": "open",
    "aberta": "open",
    "pendente": "open",
    "": "open",
    "done": "done",
    "concluida": "done",
    "concluída": "done",
    "feito": "done",
    "completed": "done",
    "in_progress": "in_progress",
    "em andamento": "in_progress",
    "cancelled": "cancelled",
    "cancelada": "cancelled",
}
LOCAL_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
WA_ANDROID = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2,4}),? (\d{1,2}):(\d{2})(?::(\d{2}))? - ([^:]{1,80}): (.*)$")
WA_IOS = re.compile(r"^‎?\[(\d{1,2})/(\d{1,2})/(\d{2,4}),? (\d{1,2}):(\d{2})(?::(\d{2}))?\] ([^:]{1,80}): (.*)$")
WA_SYSTEM = re.compile(r"^‎?\[?(\d{1,2})/(\d{1,2})/(\d{2,4}),? (\d{1,2}):(\d{2})(?::(\d{2}))?\]?( -)? ")
WA_MEDIA = re.compile(r"<(m[ií]dia oculta|media omitted)>|(arquivo de m[ií]dia oculto|[áa]udio ocultado|imagem ocultada|figurinha omitida|sticker omitted)", re.I)


class RowError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ---------------------------------------------------------------- parsing


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise invalid("Arquivo precisa estar em UTF-8.", "encoding") from exc


def detect_kind(filename: str, text: str) -> str:
    name = filename.lower()
    if name.endswith(".json"):
        return "json"
    if name.endswith(".csv"):
        return "csv"
    first = [ln for ln in text.splitlines()[:20] if ln.strip()]
    if first and sum(1 for ln in first if WA_ANDROID.match(ln) or WA_IOS.match(ln) or WA_SYSTEM.match(ln)) >= max(1, len(first) // 2):
        return "whatsapp_txt"
    return "txt_notes"


def parse_csv(text: str) -> tuple[list[dict[str, str]], str, list[str]]:
    head = text.splitlines()[0] if text.strip() else ""
    delimiter = ";" if head.count(";") > head.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        raise invalid("CSV sem cabeçalho.", "no_header")
    rows = []
    for i, row in enumerate(reader):
        if i >= MAX_ROWS:
            raise invalid(f"Limite de {MAX_ROWS} linhas excedido.", "too_many_rows")
        rows.append({(k or "").strip(): (v or "").strip() for k, v in row.items() if k is not None})
    return rows, delimiter, [f.strip() for f in reader.fieldnames]


def parse_json(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise invalid("JSON inválido.", "invalid_json") from exc
    items = data.get("items") if isinstance(data, dict) else data
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise invalid('JSON deve ser uma lista de objetos ou {"items": [...]}.', "invalid_json_shape")
    if len(items) > MAX_ROWS:
        raise invalid(f"Limite de {MAX_ROWS} itens excedido.", "too_many_rows")
    cols = sorted({k for i in items for k in i})
    return [{k: ("" if v is None else (",".join(v) if isinstance(v, list) else str(v))) for k, v in i.items()} for i in items], cols


def parse_txt_notes(text: str) -> list[dict[str, str]]:
    blocks = [b.strip() for b in re.split(r"^\s*---\s*$", text, flags=re.M) if b.strip()]
    rows = []
    for b in blocks[:MAX_ROWS]:
        lines = b.splitlines()
        rows.append({"type": "note", "title": lines[0].strip()[:300], "body": "\n".join(lines[1:]).strip()})
    return rows


def default_mapping(columns: list[str]) -> dict[str, str]:
    mapping = {}
    for col in columns:
        key = col.strip().lower()
        target = key if key in FIELDS else ALIASES.get(key)
        if target and target not in mapping:
            mapping[target] = col
    return mapping


def parse_date(value: str, accept_local: bool) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        pass
    m = LOCAL_DATE.match(value)
    if m:
        if not accept_local:
            raise RowError("local_date_needs_confirmation")
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError as exc:
            raise RowError("invalid_date") from exc
    raise RowError("invalid_date")


LOCAL_DATETIME = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})[ T](\d{1,2}):(\d{2})$")


def parse_dt(value: str, accept_local: bool = False, zone: str = "America/Sao_Paulo") -> datetime | None:
    """ISO 8601 with offset; local wall-clock values only after explicit confirmation."""
    if not value:
        return None
    m = LOCAL_DATETIME.match(value)
    try:
        if m:
            dt = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)), int(m.group(4)), int(m.group(5)))
        else:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RowError("invalid_datetime") from exc
    if dt.tzinfo is None:
        if not accept_local:
            raise RowError("datetime_without_offset")
        dt = dt.replace(tzinfo=tz(zone))
    return dt.astimezone(UTC)


def normalize_row(raw: dict[str, str], mapping: dict[str, str], accept_local: bool, zone: str) -> dict[str, Any]:
    def get(f: str) -> str:
        return (raw.get(mapping[f], "") if f in mapping else "").strip()

    kind = (get("type") or "task").lower()
    kind = {"tarefa": "task", "nota": "note", "evento": "event", "lembrete": "reminder"}.get(kind, kind)
    if kind not in ("task", "note", "event", "reminder"):
        raise RowError("unknown_type")
    title = get("title")
    if not title:
        raise RowError("missing_title")
    if len(title) > 300:
        raise RowError("title_too_long")
    tags = [t.strip() for t in re.split(r"[,;|]", get("tags")) if t.strip()]
    rec = get("recurrence") or None
    if rec:
        try:
            rec = recurrence.normalize(rec)
        except AppError as exc:
            raise RowError("invalid_recurrence") from exc
    out: dict[str, Any] = {"type": kind, "title": title, "body": get("body"), "tags": tags, "external_id": get("external_id") or None, "list": get("list") or None, "timezone": zone}
    if kind == "task":
        due_date = parse_date(get("due_date"), accept_local)
        due_at = parse_dt(get("due_at"), accept_local, zone)
        if due_date and due_at:
            due_date = None  # time-specific deadline wins; never invent 00:00
        prio = PRIORITY_MAP.get(get("priority").lower())
        status = STATUS_MAP.get(get("status").lower())
        if prio is None:
            raise RowError("invalid_priority")
        if status is None:
            raise RowError("invalid_status")
        if rec and not (due_date or due_at):
            raise RowError("recurrence_without_due")
        out.update(
            due_date=due_date.isoformat() if due_date else None,
            due_at=due_at.isoformat() if due_at else None,
            priority=prio,
            status=status,
            recurrence=rec,
            remind_at=(parse_dt(get("remind_at"), accept_local, zone) or None),
        )
        if out["remind_at"]:
            out["remind_at"] = out["remind_at"].isoformat()
    elif kind == "event":
        start_at, end_at = parse_dt(get("start_at"), accept_local, zone), parse_dt(get("end_at"), accept_local, zone)
        start_date, end_date = parse_date(get("start_date"), accept_local), parse_date(get("end_date"), accept_local)
        if start_at and end_at:
            if end_at <= start_at:
                raise RowError("end_before_start")
            out.update(all_day=False, start_at=start_at.isoformat(), end_at=end_at.isoformat())
        elif start_date:
            end_date = end_date or start_date + timedelta(days=1)
            if end_date <= start_date:
                raise RowError("end_before_start")
            out.update(all_day=True, start_date=start_date.isoformat(), end_date=end_date.isoformat())
        else:
            raise RowError("missing_event_time")
        out.update(location=get("location") or None, recurrence=rec)
    elif kind == "reminder":
        at = parse_dt(get("remind_at") or get("due_at"), accept_local, zone)
        if at is None:
            raise RowError("missing_remind_at")
        out.update(remind_at=at.isoformat(), recurrence=rec)
    return out


def fingerprint(row: dict[str, Any]) -> str:
    key = "|".join(str(row.get(k) or "").strip().lower() for k in ("type", "title", "due_date", "due_at", "start_at", "start_date", "remind_at"))
    return sha256_hex(key.encode())


def parse_whatsapp(text: str, owner_name: str, zone: str, date_order: str | None) -> tuple[list[dict[str, Any]], list[str], bool]:
    """Return (messages, authors, dates_ambiguous). Rejects exports with more than two authors (groups)."""
    entries: list[list[Any]] = []
    max_first = max_second = 0
    for line in text.splitlines():
        m = WA_ANDROID.match(line) or WA_IOS.match(line)
        if m:
            d1, d2, y, hh, mm, ss, author, body = m.groups()
            max_first, max_second = max(max_first, int(d1)), max(max_second, int(d2))
            entries.append([int(d1), int(d2), int(y), int(hh), int(mm), int(ss or 0), author.strip(), body])
        elif WA_SYSTEM.match(line):
            continue  # system line (encryption notice, group events): never imported
        elif entries:
            entries[-1][7] += "\n" + line
    if len(entries) > MAX_ROWS:
        raise invalid(f"Limite de {MAX_ROWS} mensagens excedido.", "too_many_rows")
    authors = sorted({e[6] for e in entries})
    if len(authors) > 2:
        raise invalid("A exportação tem mais de dois participantes (parece um grupo) e foi rejeitada.", "group_export_rejected")
    if owner_name not in authors:
        raise invalid("Informe exatamente o seu nome como aparece na exportação.", "owner_name_not_found")
    ambiguous = max_first <= 12 and max_second <= 12
    order = date_order or ("dmy" if max_first > 12 else ("mdy" if max_second > 12 else None))
    messages = []
    z = tz(zone)
    for idx, (a, b, y, hh, mm, ss, author, body) in enumerate(entries):
        if order is None:
            day, month = a, b
        else:
            day, month = (a, b) if order == "dmy" else (b, a)
        year = y + 2000 if y < 100 else y
        try:
            local = datetime(year, month, day, hh, mm, ss, tzinfo=z)
        except ValueError as exc:
            raise invalid("Data inválida na exportação; confira o formato dia/mês.", "invalid_date") from exc
        media = bool(WA_MEDIA.search(body))
        messages.append(
            {
                "seq": idx,
                "occurred_at": local.astimezone(UTC).isoformat(),
                "direction": "outgoing" if author == owner_name else "incoming",
                "kind": "other" if media else "text",
                "body": None if media else body.strip()[:20000],
            }
        )
    return messages, authors, ambiguous and date_order is None


# ---------------------------------------------------------------- schemas


class PreviewOut(BaseModel):
    batch_id: uuid.UUID
    kind: str
    delimiter: str | None = None
    columns: list[str] = Field(default_factory=list)
    mapping: dict[str, str] = Field(default_factory=dict)
    counts: dict[str, int]
    sample: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    warnings: list[str]
    requires_confirmation: list[str]


class CommitIn(BaseModel):
    mode: Literal["all_or_nothing", "partial"] = "all_or_nothing"
    import_duplicates: bool = False
    confirm_dates: bool = False
    analyze_all: bool = False


class BatchOut(BaseModel):
    id: uuid.UUID
    source: str
    filename: str | None
    status: str
    counts: dict[str, Any]
    created_at: datetime
    committed_at: datetime | None
    rolled_back_at: datetime | None
    errors: list[dict[str, Any]] = Field(default_factory=list)


def _batch_out(db: Session, b: ImportBatch) -> BatchOut:
    rows = db.scalars(
        select(ImportRow).where(ImportRow.batch_id == b.id, ImportRow.workspace_id == b.workspace_id, ImportRow.status.in_(["error", "duplicate", "conflict"])).order_by(ImportRow.row_index).limit(200)
    ).all()
    return BatchOut(
        id=b.id,
        source=b.source,
        filename=b.filename,
        status=b.status,
        counts=b.counts,
        created_at=b.created_at,
        committed_at=b.committed_at,
        rolled_back_at=b.rolled_back_at,
        errors=[{"row": r.row_index + 1, "status": r.status, "code": r.error_code} for r in rows],
    )


# ---------------------------------------------------------------- preview


@router.post("/imports/preview", response_model=PreviewOut, dependencies=[Depends(limit("imports", 20))])
async def preview(
    file: UploadFile = File(...),
    mapping: str | None = Form(None, description="JSON {campo_junin: coluna_arquivo}"),
    accept_local_dates: bool = Form(False),
    contact_id: uuid.UUID | None = Form(None),
    owner_name: str | None = Form(None, max_length=80),
    date_order: Literal["dmy", "mdy"] | None = Form(None),
    timezone: str | None = Form(None),
    db: Session = Depends(db_dep),
    ctx: Ctx = Depends(ctx_dep),
) -> PreviewOut:
    raw = await file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise AppError(413, "file_too_large", "Arquivo maior que 10 MB.")
    if not raw.strip():
        raise invalid("Arquivo vazio.", "empty_file")
    zone = timezone or ctx.timezone
    if not valid_timezone(zone):
        raise invalid("Fuso horário inválido.")
    text = _decode(raw)
    kind = detect_kind(file.filename or "", text)
    file_hash = sha256_hex(raw)
    warnings: list[str] = []
    confirmations: list[str] = []
    previous = db.scalar(select(ImportBatch).where(ImportBatch.workspace_id == ctx.workspace_id, ImportBatch.file_hash == file_hash, ImportBatch.status.in_(["committed", "partial"])))
    if previous:
        warnings.append("Este mesmo arquivo já foi importado antes; itens repetidos aparecem como duplicados.")
    batch = ImportBatch(workspace_id=ctx.workspace_id, source=kind, file_hash=file_hash, filename=(file.filename or "")[:200], options={"timezone": zone}, contact_id=None)
    db.add(batch)
    db.flush()
    sample: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    counts = {"total": 0, "valid": 0, "error": 0, "duplicate": 0}
    delimiter = None
    columns: list[str] = []
    used_mapping: dict[str, str] = {}

    if kind == "whatsapp_txt":
        if contact_id is None or not owner_name:
            raise invalid("Para exportação do WhatsApp, escolha o contato autorizado e informe seu nome como aparece no arquivo.", "whatsapp_options_required")
        contact = get_owned(db, Contact, contact_id, ctx.workspace_id, "Contato")
        if not contact.allowed or contact.blocked_at is not None:
            raise AppError(403, "contact_not_allowed", "Autorize o monitoramento deste contato antes de importar a conversa.")
        messages, authors, ambiguous = parse_whatsapp(text, owner_name.strip(), zone, date_order)
        if ambiguous:
            confirmations.append("date_order")
            warnings.append("Não foi possível confirmar se as datas são dia/mês ou mês/dia. Confirme o formato (padrão brasileiro: dia/mês).")
        batch.contact_id = contact.id
        batch.options = {"timezone": zone, "owner_name": owner_name.strip(), "date_order": date_order}
        for msg in messages:
            ext = sha256_hex(f"{msg['occurred_at']}|{msg['direction']}|{msg['body'] or ''}|{msg['seq']}".encode())
            exists = db.scalar(select(Message.id).where(Message.workspace_id == ctx.workspace_id, Message.source_key == f"authorized_import:{contact.id}", Message.external_id == ext))
            status = "duplicate" if exists else "valid"
            counts["total"] += 1
            counts[status] += 1
            db.add(ImportRow(workspace_id=ctx.workspace_id, batch_id=batch.id, row_index=msg["seq"], status=status, fingerprint=ext, data_enc=encrypt(json.dumps(msg), f"{ctx.workspace_id}:import")))
            if len(sample) < 20:
                sample.append({"row": msg["seq"] + 1, "status": status, **{k: msg[k] for k in ("occurred_at", "direction", "kind")}, "body": (msg["body"] or "")[:120]})
        columns = authors
        confirmations.append("messages_analysis")
    else:
        if kind == "csv":
            rows, delimiter, columns = parse_csv(text)
        elif kind == "json":
            rows, columns = parse_json(text)
        else:
            rows = parse_txt_notes(text)
            columns = ["type", "title", "body"]
        used_mapping = default_mapping(columns)
        if mapping:
            try:
                custom = json.loads(mapping)
                assert isinstance(custom, dict)
            except (json.JSONDecodeError, AssertionError) as exc:
                raise invalid("Mapeamento inválido.", "invalid_mapping") from exc
            for target, col in custom.items():
                if target not in FIELDS or (col and col not in columns):
                    raise invalid(f"Mapeamento inválido para {target}.", "invalid_mapping")
            used_mapping = {k: v for k, v in custom.items() if v}
        if "title" not in used_mapping:
            raise invalid("Não encontrei a coluna de título. Ajuste o mapeamento.", "missing_title_column")
        seen: set[str] = set()
        local_dates = False
        for i, row in enumerate(rows):
            counts["total"] += 1
            try:
                norm = normalize_row(row, used_mapping, accept_local_dates, zone)
            except RowError as exc:
                if exc.code == "local_date_needs_confirmation":
                    local_dates = True
                counts["error"] += 1
                errors.append({"row": i + 1, "code": exc.code})
                db.add(ImportRow(workspace_id=ctx.workspace_id, batch_id=batch.id, row_index=i, status="error", error_code=exc.code))
                continue
            fp = fingerprint(norm)
            dup = fp in seen or _exists(db, ctx, norm, fp)
            seen.add(fp)
            status = "duplicate" if dup else "valid"
            counts[status] += 1
            db.add(ImportRow(workspace_id=ctx.workspace_id, batch_id=batch.id, row_index=i, status=status, fingerprint=fp, data_enc=encrypt(json.dumps(norm), f"{ctx.workspace_id}:import")))
            if len(sample) < 20:
                sample.append({"row": i + 1, "status": status, **{k: v for k, v in norm.items() if v not in (None, "", [])}})
        if local_dates:
            warnings.append("Há datas no formato dd/mm/aaaa. Confirme a leitura no padrão brasileiro e gere a prévia de novo.")
    batch.mapping = used_mapping
    batch.counts = counts
    audit(db, ctx.workspace_id, ctx.actor, "import.previewed", "import_batch", batch.id, count=counts["total"], kind=kind)
    db.commit()
    return PreviewOut(
        batch_id=batch.id,
        kind=kind,
        delimiter=delimiter,
        columns=columns,
        mapping=used_mapping,
        counts=counts,
        sample=sample,
        errors=errors[:200],
        warnings=warnings,
        requires_confirmation=confirmations,
    )


def _exists(db: Session, ctx: Ctx, norm: dict[str, Any], fp: str) -> bool:
    ext = norm.get("external_id")
    model = {"task": Task, "note": Note, "event": CalendarEvent}.get(norm["type"])
    if ext and model is not None and db.scalar(select(model.id).where(model.workspace_id == ctx.workspace_id, model.external_id == ext)):  # type: ignore[attr-defined]
        return True
    return db.scalar(select(ImportRow.id).where(ImportRow.workspace_id == ctx.workspace_id, ImportRow.fingerprint == fp, ImportRow.status == "applied")) is not None


# ---------------------------------------------------------------- commit / rollback


def _apply_row(db: Session, ctx: Ctx, batch: ImportBatch, data: dict[str, Any], lists: dict[str, TaskList]) -> tuple[str, uuid.UUID]:
    t = data["type"]
    if t == "task":
        list_id = None
        if data.get("list"):
            name = data["list"][:120]
            lst = lists.get(name.lower()) or db.scalar(select(TaskList).where(TaskList.workspace_id == ctx.workspace_id, TaskList.name == name))
            if lst is None:
                lst = TaskList(workspace_id=ctx.workspace_id, name=name, import_batch_id=batch.id)
                db.add(lst)
                db.flush()
            lists[name.lower()] = lst
            list_id = lst.id
        task = create_task(
            db,
            ctx,
            TaskIn(
                title=data["title"],
                description=data.get("body") or None,
                list_id=list_id,
                priority=data["priority"],
                status=data["status"],
                due_at=data.get("due_at"),
                due_date=data.get("due_date"),
                recurrence_rule=data.get("recurrence"),
                tags=data.get("tags", []),
                timezone=data.get("timezone"),
            ),
            origin="import",
            import_batch_id=batch.id,
            external_id=data.get("external_id"),
        )
        if data.get("remind_at"):
            create_reminder(db, ctx, ReminderIn(subject=data["title"], schedule_at=data["remind_at"], task_id=task.id, timezone=data.get("timezone")), import_batch_id=batch.id)
        return "task", task.id
    if t == "note":
        n = create_note(db, ctx, NoteIn(title=data["title"], body=data.get("body") or "", tags=data.get("tags", [])), import_batch_id=batch.id, external_id=data.get("external_id"))
        return "note", n.id
    if t == "event":
        e = create_event(
            db,
            ctx,
            EventIn(
                title=data["title"],
                description=data.get("body") or None,
                all_day=data.get("all_day", False),
                start_at=data.get("start_at"),
                end_at=data.get("end_at"),
                start_date=data.get("start_date"),
                end_date=data.get("end_date"),
                location=data.get("location"),
                recurrence_rule=data.get("recurrence"),
                timezone=data.get("timezone"),
            ),
            import_batch_id=batch.id,
            external_id=data.get("external_id"),
        )
        return "event", e.id
    r = create_reminder(db, ctx, ReminderIn(subject=data["title"], schedule_at=data["remind_at"], recurrence_rule=data.get("recurrence"), timezone=data.get("timezone")), import_batch_id=batch.id)
    return "reminder", r.id


@router.post("/imports/{batch_id}/commit", response_model=BatchOut, dependencies=[Depends(limit("imports", 20))])
def commit(batch_id: uuid.UUID, body: CommitIn, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> BatchOut:
    batch = get_owned(db, ImportBatch, batch_id, ctx.workspace_id, "Importação")
    if batch.status != "previewed":
        raise AppError(409, "invalid_state", "Esta prévia já foi aplicada ou descartada.")
    if batch.source == "whatsapp_txt" and not body.confirm_dates:
        raise invalid("Confirme que as datas e a direção das mensagens na prévia estão corretas.", "confirmation_required")
    rows = db.scalars(select(ImportRow).where(ImportRow.batch_id == batch.id, ImportRow.workspace_id == ctx.workspace_id).order_by(ImportRow.row_index)).all()
    errors = [r for r in rows if r.status == "error"]
    if errors and body.mode == "all_or_nothing":
        raise invalid(f"{len(errors)} linha(s) com erro. Corrija o arquivo ou escolha importar parcialmente.", "rows_with_errors")
    applied = skipped = failed = 0
    lists: dict[str, TaskList] = {}
    contact = db.get(Contact, batch.contact_id) if batch.contact_id else None
    recent = utcnow() - timedelta(days=7)
    for r in rows:
        if r.status == "error":
            continue
        if r.status == "duplicate" and not body.import_duplicates:
            r.status = "skipped"
            skipped += 1
            r.data_enc = None
            continue
        data = json.loads(decrypt(r.data_enc, f"{ctx.workspace_id}:import") or "{}")
        try:
            with db.begin_nested():
                if batch.source == "whatsapp_txt":
                    assert contact is not None
                    env = {
                        "schema_version": "1.0",
                        "source": "authorized_import",
                        "connection_id": f"import:{batch.id}",
                        "external_id": r.fingerprint,
                        "contact_external_ref": "import",
                        "chat_kind": "direct",
                        "direction": data["direction"],
                        "occurred_at": data["occurred_at"],
                        "kind": data["kind"],
                        "body": data["body"],
                    }
                    analyze = body.analyze_all or datetime.fromisoformat(data["occurred_at"]) >= recent
                    res = ingest_envelope(db, ctx.workspace_id, env, import_batch_id=batch.id, contact_override=contact, analyze=analyze)
                    if res.status == "rejected":
                        raise RowError(res.code or "rejected")
                    if res.status == "duplicate":
                        r.status = "skipped"
                        skipped += 1
                        r.data_enc = None
                        continue
                    r.entity_type, r.entity_id = "message", res.message_id
                else:
                    r.entity_type, r.entity_id = _apply_row(db, ctx, batch, data, lists)
                r.status = "applied"
                applied += 1
        except (RowError, AppError) as exc:
            if body.mode == "all_or_nothing":
                db.rollback()
                raise invalid(f"Linha {r.row_index + 1}: {getattr(exc, 'code', 'erro')}. Nada foi importado.", "row_failed") from exc
            r.status = "error"
            r.error_code = getattr(exc, "code", "error")[:60]
            failed += 1
        r.data_enc = None  # purge copied content after use
    batch.status = "partial" if (failed or errors) else "committed"
    batch.committed_at = utcnow()
    batch.counts = {**batch.counts, "applied": applied, "skipped": skipped, "failed": failed + len(errors)}
    audit(db, ctx.workspace_id, ctx.actor, "import.committed", "import_batch", batch.id, count=applied)
    db.commit()
    return _batch_out(db, batch)


@router.post("/imports/{batch_id}/rollback", response_model=BatchOut)
def rollback(batch_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> BatchOut:
    batch = get_owned(db, ImportBatch, batch_id, ctx.workspace_id, "Importação")
    if batch.status not in ("committed", "partial"):
        raise AppError(409, "invalid_state", "Só é possível desfazer importações aplicadas.")
    models = {"task": Task, "note": Note, "event": CalendarEvent, "reminder": Reminder, "message": Message}
    removed = conflicts = 0
    for r in db.scalars(select(ImportRow).where(ImportRow.batch_id == batch.id, ImportRow.workspace_id == ctx.workspace_id, ImportRow.status == "applied")):
        model = models.get(r.entity_type or "")
        obj = db.get(model, r.entity_id) if model and r.entity_id else None
        if obj is None:
            r.status = "rolled_back"
            continue
        if hasattr(obj, "version") and obj.version != 1:
            r.status = "conflict"
            r.error_code = "edited_after_import"
            conflicts += 1
            continue
        if isinstance(obj, Task):
            db.execute(delete(Reminder).where(Reminder.task_id == obj.id, Reminder.workspace_id == ctx.workspace_id, Reminder.import_batch_id == batch.id))
        db.delete(obj)
        r.status = "rolled_back"
        removed += 1
    db.flush()
    for lst in db.scalars(select(TaskList).where(TaskList.workspace_id == ctx.workspace_id, TaskList.import_batch_id == batch.id)):
        if db.scalar(select(Task.id).where(Task.list_id == lst.id, Task.workspace_id == ctx.workspace_id).limit(1)) is None:
            db.delete(lst)
    batch.status = "rolled_back" if conflicts == 0 else "rollback_partial"
    batch.rolled_back_at = utcnow()
    batch.counts = {**batch.counts, "rolled_back": removed, "conflicts": conflicts}
    audit(db, ctx.workspace_id, ctx.actor, "import.rolled_back", "import_batch", batch.id, count=removed)
    db.commit()
    return _batch_out(db, batch)


@router.get("/imports", response_model=list[BatchOut])
def list_batches(db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> list[BatchOut]:
    rows = db.scalars(select(ImportBatch).where(ImportBatch.workspace_id == ctx.workspace_id).order_by(ImportBatch.created_at.desc()).limit(50)).all()
    return [
        BatchOut(id=b.id, source=b.source, filename=b.filename, status=b.status, counts=b.counts, created_at=b.created_at, committed_at=b.committed_at, rolled_back_at=b.rolled_back_at) for b in rows
    ]


@router.get("/imports/{batch_id}", response_model=BatchOut)
def get_batch(batch_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> BatchOut:
    return _batch_out(db, get_owned(db, ImportBatch, batch_id, ctx.workspace_id, "Importação"))


@router.delete("/imports/{batch_id}", status_code=204)
def discard_preview(batch_id: uuid.UUID, db: Session = Depends(db_dep), ctx: Ctx = Depends(ctx_dep)) -> None:
    batch = get_owned(db, ImportBatch, batch_id, ctx.workspace_id, "Importação")
    if batch.status != "previewed":
        raise AppError(409, "invalid_state", "Somente prévias não aplicadas podem ser descartadas.")
    db.delete(batch)
    db.commit()


_ = date
