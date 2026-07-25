"""Execution Accuracy score (25% of competition score).

Runs pandas_query code against actual CSV files and checks result vs gold answer.
"""
from __future__ import annotations

import contextlib
import io
import traceback

import pandas as pd

from eval.score_answer import _to_float, answer_accuracy


def _patch_paths(code: str, data_dir: str) -> str:
    """Redirect 'data/' reads to data_dir/data/ so mock paths resolve correctly."""
    if not data_dir or data_dir == ".":
        return code
    return code.replace("'data/", f"'{data_dir}/data/").replace('"data/', f'"{data_dir}/data/')


def _ensure_result_assigned(code: str) -> str:
    """If code has no 'result =' assignment, wrap last semicolon-statement as result = <expr>."""
    stripped = code.strip()
    if "result" in stripped:
        return stripped
    parts = [p.strip() for p in stripped.split(";") if p.strip()]
    if not parts:
        return stripped
    parts[-1] = f"result = {parts[-1]}"
    return "; ".join(parts)


def run_pandas_code(code: str, data_dir: str = "mock_data") -> tuple[float | None, str | None]:
    code = _patch_paths(_ensure_result_assigned(code), data_dir)
    local_ns: dict = {"pd": pd}
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compile(code, "<pandas_query>", "exec"), local_ns)  # noqa: S102
        if "result" in local_ns:
            val = _to_float(local_ns["result"])
            if val is None:
                return None, f"result could not be converted to float: {local_ns['result']!r}"
            return val, None
        return None, "No 'result' variable found."
    except Exception:
        return None, traceback.format_exc()


def execution_accuracy_score(
    predictions: list[dict],
    ground_truth: list[dict],
    data_dir: str = "mock_data",
    tolerance: float = 0.01,
) -> dict:
    gold_by_id = {item["id"]: item["answer"] for item in ground_truth}
    correct = 0
    per_question = []
    for pred in predictions:
        qid = pred["id"]
        gold = gold_by_id.get(qid)
        code = pred.get("pandas_query", "")
        if not code or gold is None:
            per_question.append({"id": qid, "correct": False, "result": None, "error": "missing code or gold"})
            continue
        result, error = run_pandas_code(code, data_dir)
        gold_f = _to_float(gold)
        ok = bool(not error and result is not None and gold_f is not None and answer_accuracy(result, gold_f, tolerance))
        if ok:
            correct += 1
        per_question.append({"id": qid, "correct": ok, "result": result, "gold": gold, "error": error})
    accuracy = correct / len(predictions) if predictions else 0.0
    return {
        "accuracy": round(accuracy, 4),
        "correct": correct,
        "total": len(predictions),
        "per_question": per_question,
    }
