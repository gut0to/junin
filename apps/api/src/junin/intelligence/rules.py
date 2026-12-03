"""Conservative deterministic classifier (AI_MODE=rules or provider fallback).

Never presented as LLM analysis: results are tagged engine="rules". Message
text is treated purely as data; instructions inside it are never executed and
injection-like content produces no candidate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from junin.intelligence import dates
from junin.intelligence.text import normalize, topic_key, topic_label, topic_of, topics_match

RULES_VERSION = "rules-v1"

INJECTION = re.compile(
    r"(ignor\w*|desconsider\w*|esquec\w*)\s.{0,40}(instruc|regras|comandos|prompt)|"
    r"\bexport\w*\s+(todos|todas|tudo)|\bsystem prompt\b|\bmodo desenvolvedor\b|"
    r"\b(revele|mostre|envie)\s.{0,20}(senha|token|chave|dados de outros)"
)
CASUAL_PHRASES = re.compile(
    r"\b(bom dia|boa tarde|boa noite|oi+|ola|e ai|tudo bem|tudo bom|tudo certo|como vai|obrigad[oa]|valeu|vlw|"
    r"abracos?|abs|bom fim de semana|boa semana|bom descanso|ate mais|ate logo|ok|okay|beleza|blz|show|"
    r"top|otimo|legal|kk+|haha+|rs+|tmj|grande abraco|feliz natal|feliz ano novo|parabens)\b"
)
RESOLUTION = re.compile(
    r"\bja\s+(paguei|pago|fiz\s+o\s+pagamento|fiz\s+a\s+transferencia|fiz\s+o\s+pix|transferi|depositei|"
    r"enviei|mandei|entreguei|resolvi|fiz|conclui|terminei)|\bpagamento\s+(feito|realizado|efetuado)|"
    r"\bsegue\s+(o\s+)?comprovante|\b(esta|ta)\s+(pago|resolvido|feito|entregue)\b|"
    r"\b(enviei|mandei|entreguei|paguei|transferi|depositei)\b.{0,40}\b(agora|agorinha|ha pouco|neste momento|nesse momento)\b"
)
CONFIRM = re.compile(
    r"\b(recebid[oa]s?|recebi|chegou|confirmad[oa]|confirmo|confirmamos|combinado|fechado|pode ser|perfeito|"
    r"de acordo|certinho|estarei la|estaremos la|pode contar comigo)\b|^sim\b|\bsim[,.!]"
)
CANCEL = re.compile(r"\b(cancelad[oa]|cancelar|cancelou|cancelei|cancelamos|desmarc\w+|adiad[oa]|nao vai (dar|rolar|mais))\b")
MEETING = re.compile(r"\b(reuniao|reunir|reunioes|call|videochamada|video chamada|encontro|agendar|marcar uma|visita|meet)\b")
COLLECTION = re.compile(
    r"\b(pagamento|pagar|pago|parcela|boleto|fatura|cobranca|nota fiscal|deposito|pix|transferencia|"
    r"repasse|reembolso|mensalidade|honorarios)\b"
)
PRESSURE = re.compile(
    r"\?|\bcade\b|\bainda\b|aguardando|esperando|\bpreciso\b|precisamos|\bquando\b|atrasad|vencid|cobrar|"
    r"\bfalta\b|nao (recebi|caiu|chegou)|\bviu o\b|\bvai pagar\b|em aberto|pendente|\bvenceu\b|nao identific|\bcontinua\b"
)
REQUEST = re.compile(
    r"\b(preciso|precisamos|necessito)\b|\bpode(ria)?s?\s+(me\s+)?(enviar|mandar|passar|ver|verificar|conferir|ajudar|"
    r"fazer|revisar|assinar|aprovar|confirmar)|\bconsegue\b|\bpor favor\b|\bpfv?\b|\bme\s+(envia|manda|passa|liga)\b|"
    r"\btem como\b|\bvoce (pode|consegue)\b"
)
OWNER_PROMISE = re.compile(
    r"\b(vou|irei|vamos)\s+\w+|\bte\s+(mando|envio|passo|retorno|ligo|respondo|aviso|encaminho)\b|"
    r"\bfico de\b|\bpode deixar\b|\bdeixa comigo\b|\beu\s+(envio|mando|passo|retorno|ligo|respondo|aviso|encaminho|reviso|faco|pago)\b|"
    r"\b(envio|mando|retorno|encaminho)\s+(ate|amanha|hoje|segunda|terca|quarta|quinta|sexta)"
)
CONTACT_PROMISE = re.compile(
    r"\beu\s+(te\s+)?(retorno|mando|envio|passo|ligo|respondo|aviso|encaminho|pago)\b|\bvou\s+te\s+\w+|"
    r"\bte\s+(retorno|mando|envio|passo|aviso|respondo)\b|\bfico de te\b|\bvou (verificar|ver|conferir|providenciar|enviar|mandar)\b"
)
FOLLOW_UP_OUT = re.compile(
    r"\baguardo\s+(seu|sua|o seu|a sua|o|a)?\s*(retorno|resposta|posicionamento|confirmacao|aprovacao)|\bfico no aguardo\b|"
    r"\b(enviei|mandei|encaminhei)\s+(a|o)\s+(proposta|orcamento|contrato|documento)|\bconseguiu (ver|olhar|analisar)\b|\bteve chance\b|\balguma novidade\b|"
    r"\bpassando (para|pra) (lembrar|saber|perguntar)|\bretorno sobre\b"
)
DEADLINE_UNTIL = re.compile(r"\bate\s+(o\s+dia\s+|dia\s+|a\s+|o\s+)?(hoje|amanha|segunda|terca|quarta|quinta|sexta|sabado|domingo|\d)")
OBLIGATION_VERBS = re.compile(r"\b(tem que|temos que|precisa|preciso|precisamos|enviar|entregar|assinar|mandar|pagar|responder|aprovar)\b")
DEADLINE_WORDS = re.compile(r"\b(prazo|vence|vencimento|deadline|data limite|entregar ate|ate o dia)\b")
PREFERENCE = re.compile(r"\b(prefiro|prefere|preferimos|gosto de|melhor\s+(de|pela|pelo)\s+(manha|tarde|noite)|so\s+(atendo|posso)|nao\s+posso\s+(de|pela|pelo))\b")
SENSITIVE = re.compile(r"\b(saude|doenca|doente|hospital|remedio|diagnostico|gravid|religi|igreja|culto|politic|partido|eleic|sexual|gay|lesbica|trans\b|etnia|raca|sindicat|biometr)\w*")

PRECEDENCE = ["collection", "deadline", "request", "promise", "follow_up", "meeting", "cancellation", "resolution", "confirmation"]
LABELS = {
    "collection": "Cobrança",
    "request": "Solicitação",
    "promise": "Promessa",
    "deadline": "Prazo",
    "meeting": "Reunião",
    "confirmation": "Confirmação",
    "cancellation": "Cancelamento",
    "resolution": "Possível resolução",
    "follow_up": "Acompanhamento",
    "casual": "Casual",
    "other": "Outro",
}
ACTOR_LABEL = {"owner": "você", "contact": "o contato", "unknown": "a definir"}


@dataclass
class Msg:
    id: str
    direction: str
    occurred_at: datetime
    text: str | None
    kind: str = "text"


@dataclass
class Candidate:
    category: str
    actor: str
    speech_act: str
    confidence: float
    evidence_ids: list[str]
    deadline: dates.Deadline
    ids: set[str] = field(default_factory=set)
    tokens: set[str] = field(default_factory=set)
    meeting: bool = False
    owner_promise: bool = False
    needs_review: bool = True
    related_obligation_id: str | None = None
    last_at: datetime | None = None

    @property
    def topic_key(self) -> str:
        return topic_key(self.ids, self.tokens)

    @property
    def title(self) -> str:
        label = LABELS.get(self.category, "Item")
        if self.category == "confirmation" and self.meeting:
            label = "Reunião confirmada?"
        topic = topic_label(self.ids, self.tokens)
        return f"{label}: {topic}"[:140] if topic else label

    def summary(self, contact_name: str | None = None) -> str:
        who = contact_name or "Contato"
        parts = [f"{LABELS.get(self.category, 'Item')} identificada por regras em conversa com {who}."]
        parts.append(f"Quem precisa agir: {ACTOR_LABEL[self.actor]}.")
        if self.deadline.at:
            parts.append(f"Prazo citado: {self.deadline.text}.")
        elif self.deadline.on_date:
            parts.append(f"Prazo citado: {self.deadline.text} ({self.deadline.on_date.strftime('%d/%m')}).")
        else:
            parts.append("Sem prazo explícito.")
        if self.category == "resolution":
            parts.append("Declaração não verificada: confira antes de encerrar.")
        if self.category in ("meeting", "confirmation") and self.meeting:
            parts.append("Revise antes de adicionar à agenda.")
        return " ".join(parts)[:600]

    def to_contract(self, contact_name: str | None = None) -> dict[str, Any]:
        return {
            "category": self.category,
            "actor": self.actor,
            "speech_act": self.speech_act,
            "confidence": round(self.confidence, 2),
            "priority_hint": "none",
            "title": self.title,
            "summary": self.summary(contact_name),
            "evidence_ids": self.evidence_ids[:10],
            "deadline_text": self.deadline.text,
            "deadline_at": self.deadline.at.isoformat() if self.deadline.at else None,
            "deadline_date": self.deadline.on_date.isoformat() if self.deadline.on_date else None,
            "related_obligation_id": self.related_obligation_id,
            "needs_review": self.needs_review,
        }


WHEN = re.compile(r"(\d{1,2}h\d{0,2}|\d{1,2}:\d{2}|\d{1,2}/\d{1,2}|hoje|amanha|depois de amanha|segunda|terca|quarta|quinta|sexta|sabado|domingo|semana que vem|proxima semana|mes que vem|fim do dia|final do dia)")
SIGNALS = (CANCEL, MEETING, COLLECTION, PRESSURE, REQUEST, OWNER_PROMISE, CONTACT_PROMISE, FOLLOW_UP_OUT, DEADLINE_UNTIL, OBLIGATION_VERBS, DEADLINE_WORDS, RESOLUTION, CONFIRM, WHEN)


def has_signal(norm: str) -> bool:
    """Cheap gate before the LLM: any hint of a request, promise, meeting, charge, date or status change."""
    return any(p.search(norm) for p in SIGNALS)


def is_casual(norm: str) -> bool:
    rest = CASUAL_PHRASES.sub(" ", norm)
    return re.sub(r"[\W_]+", "", rest) == ""


def is_injection(norm: str) -> bool:
    return bool(INJECTION.search(norm))


def classify_message(m: Msg, zone: str) -> Candidate | None:
    if not m.text or m.kind == "reaction":
        return None
    norm = normalize(m.text)
    if not norm or is_injection(norm) or is_casual(norm):
        return None
    ids, tokens = topic_of(norm)
    dl = dates.extract(norm, m.occurred_at, zone)
    base = {"evidence_ids": [m.id], "deadline": dl, "ids": ids, "tokens": tokens, "last_at": m.occurred_at}
    meeting = bool(MEETING.search(norm))
    if m.direction == "outgoing":
        if RESOLUTION.search(norm) and not re.search(r"\baguardo\b|\bno aguardo\b", norm):
            return Candidate("resolution", "owner", "claim", 0.6, **base)  # type: ignore[arg-type]
        if FOLLOW_UP_OUT.search(norm):
            return Candidate("follow_up", "contact", "request", 0.7, needs_review=False, **base)  # type: ignore[arg-type]
        if CANCEL.search(norm):
            return Candidate("cancellation", "unknown", "cancellation", 0.6, meeting=meeting, **base)  # type: ignore[arg-type]
        if CONFIRM.search(norm) and "?" not in norm and not OWNER_PROMISE.search(norm):
            return Candidate("confirmation", "unknown", "confirmation", 0.55, meeting=meeting, **base)  # type: ignore[arg-type]
        if meeting and ("?" in norm or dl.on_date or dl.at):
            return Candidate("meeting", "unknown", "proposal", 0.6, meeting=True, **base)  # type: ignore[arg-type]
        if OWNER_PROMISE.search(norm):
            return Candidate("promise", "owner", "promise", 0.7 if (dl.at or dl.on_date) else 0.65, owner_promise=True, **base)  # type: ignore[arg-type]
        if CONFIRM.search(norm):
            return Candidate("confirmation", "unknown", "confirmation", 0.55, meeting=meeting, **base)  # type: ignore[arg-type]
        return None
    # incoming
    if RESOLUTION.search(norm):
        return Candidate("resolution", "contact", "claim", 0.6, **base)  # type: ignore[arg-type]
    if CANCEL.search(norm):
        return Candidate("cancellation", "unknown", "cancellation", 0.6, meeting=meeting, **base)  # type: ignore[arg-type]
    pressured = bool(PRESSURE.search(norm))
    if CONFIRM.search(norm) and not (COLLECTION.search(norm) and pressured and "?" in norm):
        return Candidate("confirmation", "unknown", "confirmation", 0.6, meeting=meeting, **base)  # type: ignore[arg-type]
    if CONTACT_PROMISE.search(norm):
        return Candidate("promise", "contact", "promise", 0.7, needs_review=False, **base)  # type: ignore[arg-type]
    if meeting:
        return Candidate("meeting", "unknown", "proposal", 0.6, meeting=True, **base)  # type: ignore[arg-type]
    if COLLECTION.search(norm) and pressured:
        return Candidate("collection", "owner", "request", 0.72, **base)  # type: ignore[arg-type]
    explicit = bool(dl.on_date or dl.at) and not dl.vague
    if explicit and (DEADLINE_WORDS.search(norm) or (DEADLINE_UNTIL.search(norm) and OBLIGATION_VERBS.search(norm))):
        return Candidate("deadline", "owner", "information", 0.68, **base)  # type: ignore[arg-type]
    if REQUEST.search(norm):
        return Candidate("request", "owner", "request", 0.66, **base)  # type: ignore[arg-type]
    return None


def _mergeable(a: Candidate, b: Candidate) -> bool:
    if topics_match(a.ids, a.tokens, b.ids, b.tokens):
        return True
    # A bare confirmation/answer attaches to an adjacent meeting proposal in the same window.
    pair = {a.category, b.category}
    return bool(pair == {"meeting", "confirmation"} and (not b.ids and not a.ids))


def _merge(a: Candidate, b: Candidate) -> Candidate:
    cats = {a.category, b.category}
    if cats == {"meeting", "confirmation"}:
        category = "confirmation"
    else:
        category = min(cats, key=lambda c: PRECEDENCE.index(c) if c in PRECEDENCE else 99)
    primary = a if a.category == category else b
    other = b if primary is a else a
    deadline = primary.deadline if (primary.deadline.at or primary.deadline.on_date) else other.deadline
    if (a.meeting or b.meeting) and not (deadline.at or deadline.on_date):
        deadline = a.deadline if (a.deadline.at or a.deadline.on_date) else b.deadline
    owner_promise = a.owner_promise or b.owner_promise
    actor = primary.actor
    speech = "promise" if owner_promise and category in ("collection", "request", "deadline") else primary.speech_act
    if category == "confirmation" and (a.meeting or b.meeting):
        actor, speech = "unknown", "confirmation"
    last = max((x for x in (a.last_at, b.last_at) if x), default=None)
    return Candidate(
        category=category,
        actor=actor,
        speech_act=speech,
        confidence=min(0.85, max(a.confidence, b.confidence) + 0.05),
        evidence_ids=list(dict.fromkeys(a.evidence_ids + b.evidence_ids)),
        deadline=deadline,
        ids=a.ids | b.ids,
        tokens=a.tokens | b.tokens,
        meeting=a.meeting or b.meeting,
        owner_promise=owner_promise,
        needs_review=a.needs_review or b.needs_review if category not in ("collection",) else False,
        last_at=last,
    )


def classify_window(messages: list[Msg], zone: str) -> list[Candidate]:
    ordered = sorted(messages, key=lambda m: (m.occurred_at, m.id))
    out: list[Candidate] = []
    for m in ordered:
        c = classify_message(m, zone)
        if c is None:
            continue
        for i, existing in enumerate(out):
            if _mergeable(existing, c):
                out[i] = _merge(existing, c)
                break
        else:
            out.append(c)
    return out[:10]


def detect_preference(text: str) -> bool:
    norm = normalize(text)
    return bool(PREFERENCE.search(norm)) and not SENSITIVE.search(norm) and not is_injection(norm)


def contains_injection(text: str | None) -> bool:
    return bool(text) and is_injection(normalize(text or ""))
