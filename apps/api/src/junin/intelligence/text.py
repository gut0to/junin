from __future__ import annotations

import re
import unicodedata

STOPWORDS = frozenset(
    """
    a aguardando aguardo ainda algum alguma ali amanha ano ao aos aquela aquele aqui aquilo as ate
    aviso boa bom cade cancelada cancelado cancelou certo com como conferir confirmada confirmado
    confirmo consegue da das de depois dessa desse desta deste dia disso do domingo dos e ela elas
    ele eles em entao enviar enviei envio era esperando essa esse esta estar este estou eu favor
    feira fica fico fiz foi h ha hoje hora horas ira irei isso isto ja la lhe ligo logo mais mandar
    mandei mando mas me menos mes meu min minha muito na nada nao nas no noite nos o obrigada
    obrigado oi ok ola onde ontem os ou outra outras outro outros para passar passo pf pfv pode
    podemos poderia pois por porque pra precisa precisamos preciso pro prometi prometido quais qual
    quando quarta que quinta recebi recebida recebido respondo retorno reuniao reunioes reunir
    sabado sao se segunda sem semana ser seu sexta sim so sua tambem tarde te tem temos tenho ter
    terca teu toda todo tu tua tudo um uma umas uns urgente vai vamos vc vcs ver verificar viu voce
    voces vos vou sobre segue seguem anexo anexa anexado anexei desde entre contra apos sob
    """.split()
)

IDENT_NOUNS = r"(parcela|contrato|nota|nf|pedido|fatura|boleto|proposta|orcamento|projeto|item|lote|etapa|os|chamado|processo|documento)"
IDENT_RE = re.compile(IDENT_NOUNS + r"\s+(?:n[o.]?\s*|numero\s+|#)?(\d[\w./-]*)")
LETTER_IDENT_RE = re.compile(r"\b(parcela|contrato|etapa|lote|item|fase|bloco)\s+([a-z])(?=$|[\s?!.,;:])")


def normalize(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    stripped = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", stripped).strip()


def identifiers(norm: str) -> set[str]:
    found = {f"{m.group(1)} {m.group(2)}" for m in IDENT_RE.finditer(norm)}
    found |= {f"{m.group(1)} {m.group(2)}" for m in LETTER_IDENT_RE.finditer(norm) if m.group(2) not in ("e", "o")}
    return found


def content_tokens(norm: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", norm)
    return {w for w in words if len(w) > 2 and w not in STOPWORDS and not re.fullmatch(r"\d+h?\d*", w)}


def topic_of(norm: str) -> tuple[set[str], set[str]]:
    return identifiers(norm), content_tokens(norm)


def topics_match(a_ids: set[str], a_tokens: set[str], b_ids: set[str], b_tokens: set[str]) -> bool:
    """Conservative topic similarity: distinct identifiers never merge."""
    if a_ids and b_ids:
        return bool(a_ids & b_ids)
    if not a_tokens or not b_tokens:
        return False
    inter = a_tokens & b_tokens
    if not inter:
        return False
    jaccard = len(inter) / len(a_tokens | b_tokens)
    return jaccard >= 0.34 or a_tokens <= b_tokens or b_tokens <= a_tokens


def topic_key(ids: set[str], tokens: set[str]) -> str:
    parts = sorted(ids) or sorted(tokens)[:6]
    return " ".join(parts)[:300]


def topic_label(ids: set[str], tokens: set[str]) -> str:
    if ids:
        return ", ".join(sorted(ids))
    return ", ".join(sorted(tokens)[:4])
