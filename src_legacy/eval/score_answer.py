"""Answer Accuracy score (25% of competition score).

A prediction is correct if it's within tolerance% of the gold answer.
Default tolerance = 1% (0.01), matching typical competition rules.
"""


def answer_accuracy(pred: float, gold: float, tolerance: float = 0.01) -> bool:
    """Return True if pred is within tolerance fraction of gold."""
    if gold == 0:
        return abs(pred) < 1e-9
    return abs(pred - gold) / abs(gold) <= tolerance


def answer_accuracy_score(predictions: list[dict], ground_truth: list[dict], tolerance: float = 0.01) -> dict:
    """Compute answer accuracy across all questions.

    Args:
        predictions: list of {id, answer: float}
        ground_truth: list of {id, answer: float}
        tolerance: relative tolerance (default 1%)

    Returns:
        dict with accuracy and per_question details
    """
    gold_by_id = {item["id"]: item["answer"] for item in ground_truth}
    correct = 0
    per_question = []

    for pred in predictions:
        qid = pred["id"]
        gold = gold_by_id.get(qid)
        pred_val = pred.get("answer")

        if gold is None or pred_val is None:
            ok = False
        else:
            ok = answer_accuracy(float(pred_val), float(gold), tolerance)

        if ok:
            correct += 1
        per_question.append({
            "id": qid,
            "correct": ok,
            "pred": pred_val,
            "gold": gold,
        })

    accuracy = correct / len(predictions) if predictions else 0.0
    return {"accuracy": round(accuracy, 4), "correct": correct, "total": len(predictions), "per_question": per_question}
