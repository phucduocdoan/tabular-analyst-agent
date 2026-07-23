"""F2 macro score for Table Retrieval (50% of competition score).

F2 weights recall over precision (beta=2):
  F2 = (1 + 4) * P * R / (4 * P + R)
"""
from __future__ import annotations


def f2_score(pred_tables: list[str], gold_tables: list[str]) -> float:
    if not gold_tables:
        return 1.0 if not pred_tables else 0.0
    pred_set = set(pred_tables)
    gold_set = set(gold_tables)
    tp = len(pred_set & gold_set)
    if tp == 0:
        return 0.0
    precision = tp / len(pred_set)
    recall = tp / len(gold_set)
    return (5 * precision * recall) / (4 * precision + recall)


def f2_macro(predictions: list[dict], ground_truth: list[dict]) -> dict:
    gold_by_id = {item["id"]: item["relevant_docs"] for item in ground_truth}
    scores = []
    per_question = []
    for pred in predictions:
        qid = pred["id"]
        gold = gold_by_id.get(qid, [])
        score = f2_score(pred.get("relevant_docs", []), gold)
        scores.append(score)
        per_question.append({"id": qid, "f2": round(score, 4)})
    macro = sum(scores) / len(scores) if scores else 0.0
    return {"macro_f2": round(macro, 4), "per_question": per_question}
