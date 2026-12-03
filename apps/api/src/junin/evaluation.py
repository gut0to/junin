"""Offline evaluation of the rules classifier against a labeled fictitious dataset.

Reports accuracy, per-category precision/recall, a confusion matrix, precision
for alert-worthy predictions and recall for critical obligations (docs/01 R-eval).
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from junin.intelligence.rules import Msg, classify_window

ANCHOR = datetime.fromisoformat("2026-12-02T09:00:00-03:00")
ZONE = "America/Sao_Paulo"
NONE = "none"
ALERT_CATEGORIES = {"collection", "deadline", "request"}
CRITICAL = {"collection", "deadline"}
OBLIGATION_CATEGORIES = {"collection", "deadline", "request", "promise", "meeting", "follow_up"}


def predict(messages: list[dict[str, str]]) -> tuple[str, str | None]:
    msgs = [Msg(f"m{i}", m["direction"], ANCHOR + timedelta(minutes=i), m["body"]) for i, m in enumerate(messages)]
    cands = classify_window(msgs, ZONE)
    if not cands:
        return NONE, None
    best = max(cands, key=lambda c: c.confidence)
    return best.category, best.actor


def evaluate(examples: list[dict[str, Any]]) -> dict[str, Any]:
    confusion: dict[str, Counter[str]] = defaultdict(Counter)
    errors: list[dict[str, Any]] = []
    correct = actor_ok = actor_n = 0
    for ex in examples:
        exp = ex["expected"]["category"] or NONE
        got, actor = predict(ex["messages"])
        confusion[exp][got] += 1
        if got == exp:
            correct += 1
            if ex["expected"].get("actor"):
                actor_n += 1
                actor_ok += int(actor == ex["expected"]["actor"])
        else:
            errors.append({"id": ex["id"], "expected": exp, "got": got})
    labels = sorted({*confusion, *(g for row in confusion.values() for g in row)})
    per: dict[str, dict[str, float]] = {}
    for lab in labels:
        tp = confusion[lab][lab]
        fp = sum(confusion[o][lab] for o in labels if o != lab)
        fn = sum(n for g, n in confusion[lab].items() if g != lab)
        per[lab] = {
            "precision": round(tp / (tp + fp), 3) if tp + fp else 1.0,
            "recall": round(tp / (tp + fn), 3) if tp + fn else 1.0,
            "support": tp + fn,
        }
    alert_pred = sum(confusion[o][g] for o in labels for g in ALERT_CATEGORIES)
    alert_tp = sum(confusion[o][g] for o in labels for g in ALERT_CATEGORIES if o in OBLIGATION_CATEGORIES)
    crit_total = sum(sum(confusion[c].values()) for c in CRITICAL)
    crit_found = sum(n for c in CRITICAL for g, n in confusion[c].items() if g in OBLIGATION_CATEGORIES)
    return {
        "examples": len(examples),
        "accuracy": round(correct / len(examples), 3) if examples else 0.0,
        "actor_accuracy_on_correct": round(actor_ok / actor_n, 3) if actor_n else 1.0,
        "alert_precision": round(alert_tp / alert_pred, 3) if alert_pred else 1.0,
        "critical_recall": round(crit_found / crit_total, 3) if crit_total else 1.0,
        "per_category": per,
        "confusion": {k: dict(v) for k, v in sorted(confusion.items())},
        "errors": errors,
        "limitations": [
            "Dataset fictício e pequeno; não representa a variedade de conversas reais.",
            "Motor de regras pt-BR: ironia, contexto longo e gírias regionais podem falhar.",
            "Avaliação por janela com a categoria de maior confiança; janelas mistas são simplificadas.",
        ],
    }


def run_eval(dataset: str) -> str:
    data = json.loads(Path(dataset).read_text(encoding="utf-8"))
    return json.dumps(evaluate(data["examples"]), ensure_ascii=False, indent=2)
