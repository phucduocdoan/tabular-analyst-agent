"""Execution Accuracy score (25% of competition score).

Runs the pandas_query code against actual CSV files and checks if the
result matches gold answer within tolerance.
"""

import io
import contextlib
import traceback
import pandas as pd

from eval.score_answer import answer_accuracy


def run_pandas_code(code: str, data_dir: str = "mock_data") -> tuple[float | None, str | None]:
    """Execute pandas code string, return (result_float, error_string).

    Patches 'data/' paths in code to '{data_dir}/data/' so mock data works
    without changing the pandas_query strings stored in ground truth.
    """
    if data_dir and data_dir != ".":
        code = code.replace("'data/", f"'{data_dir}/data/").replace('"data/', f'"{data_dir}/data/')
    local_ns: dict = {"pd": pd}
    stdout_buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(stdout_buf):
            exec(compile(code, "<pandas_query>", "exec"), local_ns)  # noqa: S102
        # Look for 'result' variable first, then last expression value
        if "result" in local_ns:
            return float(local_ns["result"]), None
        # exec doesn't return last expression — code must assign result
        return None, "No 'result' variable found. Code must assign to 'result'."
    except Exception:
        return None, traceback.format_exc()


def _make_executable(code: str) -> str:
    """Ensure code assigns final expression to 'result'.

    pandas_query strings in ground truth end with a bare expression
    (e.g. 'df = ...; float(df[...][...].values[0])') which exec() ignores.
    We split on ';', assign the last statement to result, and rejoin.
    """
    stripped = code.strip()
    if "result" in stripped:
        return stripped
    # Split on semicolons and wrap last statement as result=
    parts = [p.strip() for p in stripped.split(";") if p.strip()]
    if not parts:
        return stripped
    parts[-1] = f"result = {parts[-1]}"
    return "; ".join(parts)


def execution_accuracy(
    pandas_code: str,
    gold: float,
    data_dir: str = "mock_data",
    tolerance: float = 0.01,
) -> tuple[bool, float | None, str | None]:
    """Run pandas_code and compare output to gold.

    Returns:
        (ok: bool, result: float|None, error: str|None)
    """
    exec_code = _make_executable(pandas_code)
    result, error = run_pandas_code(exec_code, data_dir)
    if error:
        return False, None, error
    ok = answer_accuracy(result, gold, tolerance)
    return ok, result, None


def execution_accuracy_score(
    predictions: list[dict],
    ground_truth: list[dict],
    data_dir: str = "mock_data",
    tolerance: float = 0.01,
) -> dict:
    """Compute execution accuracy across all questions.

    Args:
        predictions: list of {id, pandas_query: str}
        ground_truth: list of {id, answer: float}

    Returns:
        dict with accuracy and per_question details
    """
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

        ok, result, error = execution_accuracy(code, float(gold), data_dir, tolerance)
        if ok:
            correct += 1
        per_question.append({
            "id": qid,
            "correct": ok,
            "result": result,
            "gold": gold,
            "error": error,
        })

    accuracy = correct / len(predictions) if predictions else 0.0
    return {"accuracy": round(accuracy, 4), "correct": correct, "total": len(predictions), "per_question": per_question}
