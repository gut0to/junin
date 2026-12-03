"""Conversation windowing, classification, validation and reconciliation.

Every step re-checks eligibility (contact allowed and not blocked) and is
idempotent: re-running an analysis for the same window/input/prompt reuses
the stored result, and obligations/alerts are upserted by durable keys.
"""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import jsonschema
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from junin.config import get_settings
from junin.intelligence import dates, llm, priority, rules
from junin.intelligence.text import normalize, topic_of, topics_match
from junin.models import (
    Alert,
    Analysis,
    AnalysisWindow,
    Contact,
    Evidence,
    Feedback,
    MemoryFact,
    Message,
    Obligation,
    Outbox,
)
from junin.security.crypto import decrypt, encrypt
from junin.services import auto_actions
from junin.services.notifications import notify
from junin.services.preferences import BAND_ORDER, PreferencesData, band_for, get_prefs
from junin.services.runtime import effective
from junin.timeutil import tz, utcnow

log = logging.getLogger("junin.pipeline")
ACTIVE = ("proposed", "open", "waiting", "resolution_suggested")
FAST_PATH = re.compile(r"\b(urgente|agora|hoje|ate as|imediat)")
CONTEXT_LIMIT = 20


def body_of(m: Message) -> str | None:
    return decrypt(m.body_enc, f"{m.workspace_id}:message") if m.body_enc else None


# ---------------------------------------------------------------- windowing


def assign_window(db: Session, message_id: uuid.UUID) -> uuid.UUID | None:
    m = db.get(Message, message_id)
    if m is None or m.window_id is not None:
        return m.window_id if m else None
    s = get_settings()
    now = utcnow()
    text = body_of(m) or ""
    fast = bool(FAST_PATH.search(normalize(text)))
    w = db.scalar(select(AnalysisWindow).where(AnalysisWindow.workspace_id == m.workspace_id, AnalysisWindow.contact_id == m.contact_id, AnalysisWindow.state == "open").with_for_update())
    debounce = timedelta(seconds=s.analysis_debounce_seconds)
    if w is None:
        w = AnalysisWindow(
            workspace_id=m.workspace_id,
            contact_id=m.contact_id,
            first_message_at=m.occurred_at,
            last_message_at=m.occurred_at,
            opened_at=now,
            due_at=now if fast else now + debounce,
            fast_path=fast,
        )
        db.add(w)
        db.flush()
    else:
        w.first_message_at = min(w.first_message_at, m.occurred_at)
        w.last_message_at = max(w.last_message_at, m.occurred_at)
        hard_limit = w.opened_at + timedelta(seconds=s.analysis_max_wait_seconds)
        w.due_at = now if fast else min(hard_limit, now + debounce)
        w.fast_path = w.fast_path or fast
    m.window_id = w.id
    return w.id


def enqueue_due_windows(db: Session) -> int:
    now = utcnow()
    windows = db.scalars(select(AnalysisWindow).where(AnalysisWindow.state.in_(("open", "deferred")), AnalysisWindow.due_at <= now).with_for_update(skip_locked=True).limit(200)).all()
    for w in windows:
        # A deferred window was queued before; a fresh key lets its retry through the outbox dedupe.
        key = f"analyze:{w.id}" if w.state == "open" else f"analyze:{w.id}:{now:%Y%m%d%H%M%S}"
        w.state = "queued"
        db.execute(
            insert(Outbox)
            .values(
                id=uuid.uuid4(),
                workspace_id=w.workspace_id,
                type="analyze_window",
                entity_id=w.id,
                idempotency_key=key,
                state="pending",
                next_retry_at=now,
                payload={},
                created_at=now,
                attempts=0,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )
    return len(windows)


# ---------------------------------------------------------------- analysis


@dataclass
class ValidCandidate:
    category: str
    actor: str
    speech_act: str
    confidence: float
    title: str
    summary: str
    evidence: list[Message]
    deadline_text: str | None
    due_at: datetime | None
    due_date: date | None
    related: Obligation | None
    needs_review: bool
    meeting: bool
    ids: set[str]
    tokens: set[str]


def _context(db: Session, w: AnalysisWindow) -> tuple[list[Message], list[Message], list[Obligation]]:
    window_msgs = list(db.scalars(select(Message).where(Message.workspace_id == w.workspace_id, Message.window_id == w.id, Message.deleted_at.is_(None)).order_by(Message.occurred_at, Message.id)))
    first = window_msgs[0].occurred_at if window_msgs else w.first_message_at
    previous = list(
        db.scalars(
            select(Message)
            .where(
                Message.workspace_id == w.workspace_id,
                Message.contact_id == w.contact_id,
                Message.deleted_at.is_(None),
                Message.occurred_at <= first,
                (Message.window_id.is_(None)) | (Message.window_id != w.id),
            )
            .order_by(Message.occurred_at.desc(), Message.id.desc())
            .limit(CONTEXT_LIMIT)
        )
    )
    previous.reverse()
    obligations = list(
        db.scalars(
            select(Obligation).where(Obligation.workspace_id == w.workspace_id, Obligation.contact_id == w.contact_id, Obligation.status.in_(ACTIVE)).order_by(Obligation.updated_at.desc()).limit(20)
        )
    )
    return window_msgs, previous, obligations


def _input_hash(window_msgs: list[Message], previous: list[Message], obligations: list[Obligation]) -> str:
    h = hashlib.sha256()
    for m in [*previous, *window_msgs]:
        h.update(f"{m.id}|{m.occurred_at.isoformat()}|{m.direction}|".encode())
        h.update(hashlib.sha256((body_of(m) or "").encode()).digest())
    for o in obligations:
        h.update(f"o:{o.id}:{o.revision}:{o.status}".encode())
    return h.hexdigest()


def _llm_payload(contact: Contact, prefs: PreferencesData, window_msgs: list[Message], previous: list[Message], obligations: list[Obligation]) -> dict[str, Any]:
    def ser(m: Message, in_window: bool) -> dict[str, Any]:
        return {
            "message_id": str(m.id),
            "occurred_at": m.occurred_at.isoformat(),
            "direction": m.direction,
            "kind": m.kind,
            "text": (body_of(m) or "")[:2000],
            "in_current_window": in_window,
        }

    return {
        "timezone": prefs.timezone,
        "contact_id": str(contact.id),
        "messages": [ser(m, False) for m in previous] + [ser(m, True) for m in window_msgs],
        "open_obligations": [
            {"obligation_id": str(o.id), "kind": o.kind, "actor": o.actor, "status": o.status, "topic": o.topic, "due_date": o.due_date.isoformat() if o.due_date else None} for o in obligations
        ],
    }


_PART_OF_DAY = re.compile(r"\b(de manha|pela manha|de tarde|a tarde|pela tarde|de noite|a noite|meio[- ]dia|fim do dia|final do dia)\b")


def _deadline_in(evidence: list[Message], zone: str) -> dates.Deadline | None:
    """The most recent deadline literally written in the evidence, read by the server."""
    for m in reversed(evidence):
        d = dates.extract(normalize(body_of(m) or ""), m.occurred_at, zone)
        if d.at is not None or d.on_date is not None:
            return d
    return None


def _validate_llm(data: dict[str, Any], allowed: dict[str, Message], obligations: list[Obligation], window_ids: set[str], zone: str) -> list[ValidCandidate]:
    """Server-side validation: never trust IDs, actor, timestamps or confidence from the model."""
    jsonschema.validate(data, llm.analysis_schema())
    obl_by_id = {str(o.id): o for o in obligations}
    out: list[ValidCandidate] = []
    for c in data.get("candidates", []):
        ev_ids = c["evidence_ids"]
        if any(e not in allowed for e in ev_ids):
            log.warning("llm_candidate_rejected", extra={"code": "unknown_evidence_id"})
            continue
        if not any(e in window_ids for e in ev_ids):
            continue  # must be anchored in the new messages
        if c["category"] in ("casual",):
            continue
        evidence = sorted((allowed[e] for e in ev_ids), key=lambda m: m.occurred_at)
        directions = {m.direction for m in evidence}
        actor = c["actor"]
        needs_review = bool(c["needs_review"])
        if c["speech_act"] == "promise" and actor == "owner" and "outgoing" not in directions:
            actor, needs_review = "unknown", True
        if c["speech_act"] == "promise" and actor == "contact" and "incoming" not in directions:
            actor, needs_review = "unknown", True
        # Whoever is asked or charged is the one who acts: a request the contact sent is the owner's to do.
        if c["category"] in ("request", "collection") and actor == "contact" and directions == {"incoming"}:
            actor = "owner"
        elif c["category"] in ("request", "collection") and actor == "owner" and directions == {"outgoing"}:
            actor = "contact"
        confidence = min(float(c["confidence"]), 0.9)
        due_at = due_date = None
        anchor = evidence[0].occurred_at
        if c["deadline_at"]:
            try:
                parsed = datetime.fromisoformat(c["deadline_at"].replace("Z", "+00:00"))
                if parsed.tzinfo is not None and parsed >= anchor - timedelta(days=1):
                    due_at = parsed.astimezone(UTC)
            except ValueError:
                pass
        elif c["deadline_date"]:
            try:
                parsed_d = date.fromisoformat(c["deadline_date"])
                if parsed_d >= anchor.date() - timedelta(days=1):
                    due_date = parsed_d
            except ValueError:
                pass
        deadline_text = c["deadline_text"]
        if (due_at or due_date) and not deadline_text:
            due_at = due_date = None  # a deadline must be literally cited
        # Dates are read again by the server from the messages, anchored on each one's own time and the owner's
        # timezone. Models miss weekdays and timezones ("daqui 2 horas", "na sexta"); the server's reading wins.
        own = _deadline_in(evidence, zone)
        if own is not None:
            same_day = due_at is not None and own.on_date is not None and due_at.astimezone(tz(zone)).date() == own.on_date
            part_of_day = bool(_PART_OF_DAY.search(" ".join(normalize(body_of(m) or "") for m in evidence)))
            # The model's hour survives only for a part of the day the message names ("amanhã de manhã").
            if own.at is not None or not (same_day and part_of_day):
                due_at, due_date = own.at, own.on_date
            deadline_text = deadline_text or own.text
        related = obl_by_id.get(c["related_obligation_id"] or "")
        texts = " ".join(normalize(body_of(m) or "") for m in evidence)
        ids, tokens = topic_of(texts)
        meeting = bool(rules.MEETING.search(texts)) or "reuni" in normalize(c["title"])
        out.append(
            ValidCandidate(
                category=c["category"],
                actor=actor,
                speech_act=c["speech_act"],
                confidence=confidence,
                title=c["title"][:140],
                summary=c["summary"][:600],
                evidence=evidence,
                deadline_text=deadline_text,
                due_at=due_at,
                due_date=due_date,
                related=related,
                needs_review=needs_review or confidence < 0.65,
                meeting=meeting,
                ids=ids,
                tokens=tokens,
            )
        )
    return out


def _rules_candidates(contact: Contact, zone: str, window_msgs: list[Message], allowed: dict[str, Message]) -> tuple[list[ValidCandidate], dict[str, Any]]:
    msgs = [rules.Msg(str(m.id), m.direction, m.occurred_at, body_of(m), m.kind) for m in window_msgs]
    cands = rules.classify_window(msgs, zone)
    result = {"candidates": [c.to_contract(contact.display_name) for c in cands]}
    out = []
    for c in cands:
        out.append(
            ValidCandidate(
                category=c.category,
                actor=c.actor,
                speech_act=c.speech_act,
                confidence=c.confidence,
                title=c.title,
                summary=c.summary(contact.display_name),
                evidence=[allowed[e] for e in c.evidence_ids],
                deadline_text=c.deadline.text,
                due_at=c.deadline.at,
                due_date=c.deadline.on_date,
                related=None,
                needs_review=c.needs_review,
                meeting=c.meeting,
                ids=c.ids,
                tokens=c.tokens,
            )
        )
    return out, result


def analyze_window(db: Session, window_id: uuid.UUID) -> str:
    w = db.get(AnalysisWindow, window_id)
    if w is None:
        return "missing"
    if w.state == "done":
        return "already_done"
    contact = db.get(Contact, w.contact_id)
    prefs = get_prefs(db, w.workspace_id)
    window_msgs, previous, obligations = _context(db, w)
    if contact is None or not contact.allowed or contact.blocked_at is not None:
        w.state = "done"
        return "contact_not_allowed"
    meaningful = [m for m in window_msgs if m.kind != "reaction" and (body_of(m) or "").strip()]
    in_hash = _input_hash(window_msgs, previous, obligations)
    s = effective()
    # Only pure noise skips the model (links, emoji, "kkk", a bare "bom dia"). Anything with words goes to
    # it, and so does everything while the contact has open obligations, where even "sim" can matter.
    worth_llm = bool(obligations) or not all(rules.is_noise(normalize(body_of(m) or "")) for m in meaningful)
    provider = llm.get_provider() if s.ai_mode == "provider" and worth_llm else None
    prompt_version = llm.PROMPT_VERSION if provider else rules.RULES_VERSION
    existing = db.scalar(select(Analysis).where(Analysis.window_id == w.id, Analysis.input_hash == in_hash, Analysis.prompt_version == prompt_version))
    if existing and existing.state in ("success", "skipped"):
        w.state = "done"
        return "cached"
    a = existing or Analysis(workspace_id=w.workspace_id, window_id=w.id, prompt_version=prompt_version, input_hash=in_hash, engine="rules")
    if existing is None:
        db.add(a)
    a.attempt_count += 1
    if not meaningful:
        a.state = "skipped"
        a.error_code = "no_text"
        w.state = "done"
        return "skipped"
    allowed = {str(m.id): m for m in [*previous, *window_msgs]}
    window_ids = {str(m.id) for m in window_msgs}
    candidates: list[ValidCandidate] | None = None
    if provider is not None:
        ok, reason = llm.budget_status(db, w.workspace_id)
        if not ok:
            # Out of AI quota: keep the window and analyze it properly once the quota is back, rather
            # than settle for the keyword engine. Retried every 30 minutes.
            a.state, a.error_code = "pending", reason
            w.state, w.due_at = "deferred", utcnow() + timedelta(minutes=30)
            return "deferred"
        else:
            try:
                res = provider.classify(_llm_payload(contact, prefs, window_msgs, previous, obligations))
                llm.record_usage(db, w.workspace_id, res.tokens_in, res.tokens_out)
                candidates = _validate_llm(res.data, allowed, obligations, window_ids, prefs.timezone)
                a.engine, a.model_id, a.result = "provider", res.model_id, res.data
                a.tokens_in, a.tokens_out, a.latency_ms = res.tokens_in, res.tokens_out, res.latency_ms
            except (llm.LLMError, jsonschema.ValidationError) as exc:
                a.error_code = getattr(exc, "code", "schema_mismatch")
                llm.record_usage(db, w.workspace_id, 0, 0, error=True)
                log.warning("llm_fallback_rules", extra={"code": a.error_code})
    if candidates is None:
        candidates, result = _rules_candidates(contact, prefs.timezone, window_msgs, allowed)
        a.engine, a.model_id, a.result = "rules", rules.RULES_VERSION, result
    for c in candidates:
        o = reconcile(db, contact, prefs, c, a.engine)
        if o is not None:
            auto_actions.apply(db, contact, o, prefs.timezone)
    _infer_memory(db, contact, window_msgs)
    a.state = "success"
    w.state = "done"
    return "success"


# ---------------------------------------------------------------- reconciliation


def _find_match(db: Session, contact: Contact, c: ValidCandidate, statuses: tuple[str, ...]) -> Obligation | None:
    if c.related is not None and c.related.status in statuses:
        return c.related
    rows = db.scalars(
        select(Obligation).where(Obligation.workspace_id == contact.workspace_id, Obligation.contact_id == contact.id, Obligation.status.in_(statuses)).order_by(Obligation.updated_at.desc()).limit(50)
    ).all()
    for o in rows:
        o_ids, o_tokens = topic_of(o.topic_key)
        if topics_match(c.ids, c.tokens, o_ids, o_tokens):
            return o
    if not c.ids and not c.tokens and rows:
        # bare short answer ("sim", "confirmado"): attach to the latest compatible open item
        for o in rows:
            if c.category == "confirmation" and o.kind in ("meeting", "request", "promise", "follow_up", "collection"):
                return o
            if c.category in ("cancellation",) and o.kind == "meeting":
                return o
    return None


def _add_evidence(db: Session, o: Obligation, msgs: list[Message]) -> None:
    for m in msgs:
        text = body_of(m) or ""
        db.execute(
            insert(Evidence)
            .values(
                id=uuid.uuid4(),
                workspace_id=o.workspace_id,
                obligation_id=o.id,
                message_id=m.id,
                excerpt_enc=encrypt(text[:280], f"{o.workspace_id}:evidence"),
                source_timestamp=m.occurred_at,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
            .on_conflict_do_nothing(constraint="uq_evidence_obligation_message")
        )
    o.last_evidence_at = max([m.occurred_at for m in msgs] + ([o.last_evidence_at] if o.last_evidence_at else []))


def _recently_irrelevant(db: Session, contact: Contact, c: ValidCandidate) -> bool:
    since = utcnow() - timedelta(days=60)
    rows = db.execute(
        select(Obligation.topic_key)
        .join(Alert, (Alert.obligation_id == Obligation.id) & (Alert.workspace_id == Obligation.workspace_id))
        .join(Feedback, (Feedback.entity_id == Alert.id) & (Feedback.workspace_id == Alert.workspace_id))
        .where(Obligation.contact_id == contact.id, Obligation.workspace_id == contact.workspace_id, Feedback.type == "irrelevant", Feedback.created_at >= since)
    ).all()
    for (key,) in rows:
        ids, tokens = topic_of(key)
        if topics_match(c.ids, c.tokens, ids, tokens):
            return True
    return False


def reconcile(db: Session, contact: Contact, prefs: PreferencesData, c: ValidCandidate, engine: str) -> Obligation | None:
    now = utcnow()
    from junin.intelligence.text import topic_key, topic_label

    key = topic_key(c.ids, c.tokens)
    match = _find_match(db, contact, c, ACTIVE)

    if c.category in ("resolution", "confirmation", "cancellation") and match is not None:
        if match.status not in ("resolved", "dismissed"):
            if c.category == "confirmation" and match.kind == "meeting":
                match.summary = "Confirmação recebida. Revise antes de adicionar à agenda."
                if c.due_at and not match.due_at:
                    match.due_at = c.due_at
                match.needs_review = True
            else:
                match.status = "resolution_suggested"
                match.summary = (
                    "Possível resolução informada na conversa (não verificada). Confirme para encerrar."
                    if c.category != "cancellation"
                    else "Cancelamento informado na conversa. Revise a agenda e confirme."
                )
            match.revision += 1
            _add_evidence(db, match, c.evidence)
            _upsert_alert(db, contact, prefs, match, c, engine, review_only=True)
        return match

    if c.category == "confirmation" and not c.meeting:
        return None  # e.g. "pagamento recebido": no new collection/obligation without an open item

    if match is None:
        closed = _find_match(db, contact, c, ("resolved", "dismissed"))
        if closed is not None and closed.user_override and closed.updated_at > now - timedelta(days=30):
            _add_evidence(db, closed, c.evidence)
            closed.revision += 1
            _upsert_alert(db, contact, prefs, closed, c, engine, review_only=True, reopened_hint=True)
            return closed

    kind = "meeting" if (c.meeting and c.category in ("meeting", "confirmation")) else c.category
    if match is None:
        status = "proposed"
        if c.category == "resolution":
            status = "resolution_suggested"
        elif c.actor == "contact" and c.category in ("promise", "follow_up"):
            status = "waiting"
        match = Obligation(
            workspace_id=contact.workspace_id,
            # The AI writes a readable title ("Envio do orçamento da reforma"); the keyword label is only a fallback.
            topic=(c.title.strip()[:300] if engine != "rules" and c.title.strip() else "") or topic_label(c.ids, c.tokens) or c.title,
            topic_key=key or c.title.lower()[:300],
            kind=kind,
            actor=c.actor,
            speech_act=c.speech_act,
            status=status,
            summary=c.summary,
            due_at=c.due_at,
            due_date=c.due_date,
            deadline_text=c.deadline_text,
            contact_id=contact.id,
            confidence=c.confidence,
            needs_review=c.needs_review,
            waiting_since=c.evidence[-1].occurred_at if status == "waiting" else None,
            engine=engine,
        )
        db.add(match)
        db.flush()
    else:
        escalate = (
            c.category != match.kind and rules.PRECEDENCE.index(c.category) < rules.PRECEDENCE.index(match.kind) if (c.category in rules.PRECEDENCE and match.kind in rules.PRECEDENCE) else False
        )
        if escalate and not match.user_override:
            match.kind = c.category
            match.actor = c.actor
        if c.speech_act == "promise" and c.actor == "owner":
            match.speech_act = "promise"
        if (c.due_at or c.due_date) and not match.user_override:
            match.due_at, match.due_date, match.deadline_text = c.due_at, c.due_date, c.deadline_text
        match.confidence = max(match.confidence, c.confidence)
        match.revision += 1
        if match.status == "waiting" and c.actor == "contact" and c.category == "promise":
            match.waiting_since = c.evidence[-1].occurred_at
    _add_evidence(db, match, c.evidence)
    _upsert_alert(db, contact, prefs, match, c, engine)
    return match


def _upsert_alert(
    db: Session,
    contact: Contact,
    prefs: PreferencesData,
    o: Obligation,
    c: ValidCandidate,
    engine: str,
    review_only: bool = False,
    reopened_hint: bool = False,
) -> Alert | None:
    now = utcnow()
    dedupe = f"obligation:{o.id}"
    alert = db.scalar(select(Alert).where(Alert.workspace_id == o.workspace_id, Alert.dedupe_key == dedupe, Alert.state.in_(["unread", "read", "snoozed"])))
    occurrences = (alert.count + 1) if alert else 1
    score = priority.score(o.kind, o.actor, o.speech_act, now, o.due_at, o.due_date, prefs.timezone, contact.priority, occurrences)
    if review_only:
        score = min(score, prefs.thresholds.moderate)
        score = max(score, prefs.thresholds.low)
    suppressed = _recently_irrelevant(db, contact, c) if alert is None else False
    if suppressed:
        score = max(0, score - 20)
    o.priority_score = score
    band = band_for(score, prefs)
    if band is None:
        return alert
    if band == "critical" and o.confidence < 0.65:
        band = "high"  # low confidence never triggers critical push
    title = c.title
    if review_only:
        title = ("Novo sinal sobre assunto encerrado: " if reopened_hint else "Revisar: ") + c.title
    summary = o.summary or c.summary
    notify_now = False
    if alert is None:
        alert = Alert(
            workspace_id=o.workspace_id,
            obligation_id=o.id,
            contact_id=contact.id,
            dedupe_key=dedupe,
            category=o.kind,
            priority=score,
            band=band,
            confidence=o.confidence,
            needs_review=o.needs_review or review_only,
            title=title[:200],
            summary=summary,
            state="unread",
            count=1,
            last_event_at=now,
            engine=engine,
        )
        db.add(alert)
        db.flush()
        notify_now = not suppressed
    else:
        old_band = alert.band
        alert.count += 1
        alert.priority, alert.band, alert.title, alert.summary = score, band, title[:200], summary
        alert.category, alert.confidence, alert.last_event_at, alert.engine = o.kind, o.confidence, now, engine
        alert.needs_review = alert.needs_review or review_only
        escalated = BAND_ORDER[band] > BAND_ORDER.get(old_band, 0)
        cooldown_over = alert.last_notified_at is None or now - alert.last_notified_at >= timedelta(minutes=prefs.alert_cooldown_minutes)
        if escalated and alert.state in ("read", "snoozed"):
            alert.state, alert.snooze_until = "unread", None
        elif alert.state == "read" and cooldown_over:
            alert.state = "unread"
        notify_now = escalated or (cooldown_over and alert.state != "snoozed")
    if notify_now:
        alert.last_notified_at = now
        alert.last_notified_band = band
        notify(
            db,
            o.workspace_id,
            f"alert:{alert.id}:{alert.count}",
            "alert",
            alert.title,
            alert.summary,
            band,
            "alert",
            alert.id,
            f"/inbox?open={alert.id}",
            critical=band == "critical",
        )
    return alert


# ---------------------------------------------------------------- memory


def _infer_memory(db: Session, contact: Contact, msgs: list[Message]) -> None:
    for m in msgs:
        if m.direction != "incoming":
            continue
        text = body_of(m) or ""
        if not rules.detect_preference(text):
            continue
        exists = db.scalar(select(MemoryFact.id).where(MemoryFact.workspace_id == m.workspace_id, MemoryFact.source_type == "message", MemoryFact.source_id == m.id))
        if exists:
            continue
        fact = MemoryFact(
            workspace_id=m.workspace_id,
            contact_id=contact.id,
            title=f"Preferência de {contact.display_name}"[:200],
            fact=f"Preferência mencionada: {text[:200]}",
            kind="preference",
            origin="rules",
            tags=["preferencia"],
            source_type="message",
            source_id=m.id,
            confidence=0.5,
            observed_at=m.occurred_at,
            status="inferred",
            expires_at=utcnow() + timedelta(days=365),
        )
        db.add(fact)
        db.flush()
        db.add(Evidence(workspace_id=m.workspace_id, memory_fact_id=fact.id, message_id=m.id, excerpt_enc=encrypt(text[:280], f"{m.workspace_id}:evidence"), source_timestamp=m.occurred_at))


def touch_followups(db: Session) -> int:
    """Follow-ups for obligations waiting on the contact beyond N business days."""
    now = utcnow()
    count = 0
    rows = db.scalars(select(Obligation).where(Obligation.status == "waiting", Obligation.followup_alerted_at.is_(None), Obligation.waiting_since.is_not(None)).limit(500)).all()
    for o in rows:
        prefs = get_prefs(db, o.workspace_id)
        assert o.waiting_since is not None
        if business_days_between(o.waiting_since, now) < prefs.followup_business_days:
            continue
        replied = db.scalar(
            select(Message.id)
            .where(
                Message.workspace_id == o.workspace_id,
                Message.contact_id == o.contact_id,
                Message.direction == "incoming",
                Message.occurred_at > o.waiting_since,
                Message.deleted_at.is_(None),
            )
            .limit(1)
        )
        if replied is not None and _related_reply(db, o):
            continue
        contact = db.get(Contact, o.contact_id) if o.contact_id else None
        if contact is None or not contact.allowed:
            continue
        o.followup_alerted_at = now
        o.revision += 1
        c = ValidCandidate(
            category="follow_up",
            actor="owner",
            speech_act="request",
            confidence=0.7,
            title=f"Acompanhar: {o.topic}"[:140],
            summary=f"Sem retorno relacionado há {prefs.followup_business_days} dias úteis. Considere fazer um acompanhamento.",
            evidence=[],
            deadline_text=None,
            due_at=None,
            due_date=None,
            related=o,
            needs_review=True,
            meeting=False,
            ids=set(),
            tokens=set(),
        )
        o.summary = c.summary
        _upsert_alert(db, contact, prefs, o, c, "rules")
        count += 1
    return count


def _related_reply(db: Session, o: Obligation) -> bool:
    """A casual reply does not resolve a pending follow-up; only a related message does."""
    msgs = db.scalars(select(Message).where(Message.workspace_id == o.workspace_id, Message.contact_id == o.contact_id, Message.direction == "incoming", Message.occurred_at > o.waiting_since)).all()
    o_ids, o_tokens = topic_of(o.topic_key)
    for m in msgs:
        norm = normalize(body_of(m) or "")
        if not norm or rules.is_casual(norm):
            continue
        ids, tokens = topic_of(norm)
        if topics_match(ids, tokens, o_ids, o_tokens):
            return True
    return False


def business_days_between(start: datetime, end: datetime) -> int:
    days = 0
    d = start.date()
    while d < end.date():
        d += timedelta(days=1)
        if d.weekday() < 5:
            days += 1
    return days


def mark_obligation(db: Session, o: Obligation, status: str) -> None:
    o.status = status
    o.user_override = True
    o.needs_review = False
    o.revision += 1
    db.execute(
        update(Alert)
        .where(Alert.obligation_id == o.id, Alert.workspace_id == o.workspace_id, Alert.state.in_(["unread", "read", "snoozed"]))
        .values(state="resolved" if status in ("resolved", "dismissed") else Alert.state, updated_at=utcnow())
    )


__all__ = ["analyze_window", "assign_window", "dates", "enqueue_due_windows", "touch_followups"]
