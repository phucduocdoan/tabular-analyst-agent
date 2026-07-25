"""Answer Accuracy score (25% of competition score).

A prediction is correct if it's within tolerance% of the gold answer.
Default tolerance = 1% (0.01).
"""
from __future__ import annotations

import re


def _to_float(val) -> float | None:
    """Convert val to float, extracting the first number from strings if needed."""
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        pass
    candidates = re.findall(r"-?[\d]+(?:\.\d+)?(?:[eE][+-]?\d+)?", str(val))
    if not candidates:
        return None
    return max((float(c) for c in candidates), key=abs)


def answer_accuracy(pred: float, gold: float, tolerance: float = 0.01) -> bool:
    if gold == 0:
        return abs(pred) < 1e-9
    return abs(pred - gold) / abs(gold) <= tolerance


def answer_accuracy_score(
    predictions: list[dict],
    ground_truth: list[dict],
    tolerance: float = 0.01,
) -> dict:
    gold_by_id = {item["id"]: item["answer"] for item in ground_truth}
    correct = 0
    per_question = []
    for pred in predictions:
        qid = pred["id"]
        gold = gold_by_id.get(qid)
        pred_val = pred.get("answer")
        pred_float = _to_float(pred_val)
        gold_float = _to_float(gold)
        if pred_float is None or gold_float is None:
            ok = False
        else:
            ok = answer_accuracy(pred_float, gold_float, tolerance)
        if ok:
            correct += 1
        per_question.append({"id": qid, "correct": ok, "pred": pred_val, "gold": gold})
    accuracy = correct / len(predictions) if predictions else 0.0
    return {
        "accuracy": round(accuracy, 4),
        "correct": correct,
        "total": len(predictions),
        "per_question": per_question,
    }
