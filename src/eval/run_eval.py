"""Eval scorer for tabular agent predictions.

Usage:
    # Self-check (use ground truth as predictions, expect score=1.0):
    python -m eval.run_eval

    # Score a predictions JSON file:
    python -m eval.run_eval --predictions predictions.json

    # Score a run folder (reads predictions.json inside, writes scores back):
    python -m eval.run_eval --predictions runs/2026-07-23_143022_bctc_questions/

Generate predictions first with:
    python -m pipeline.runner --questions mock_data/benchmark/all/questions.json \\
        --catalog mock_data/catalogs/bctc.json --data-dir mock_data
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from eval.score_answer import _to_float, answer_accuracy, answer_accuracy_score
from eval.score_execution import execution_accuracy_score, run_pandas_code
from eval.score_retrieval import f2_macro

MOCK_DIR = Path("mock_data")
GROUND_TRUTH_PATH = MOCK_DIR / "benchmark" / "all" / "answers.json"


# ---------------------------------------------------------------------------
# I/O helpers
# ---------------------------------------------------------------------------

def load_json(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _resolve_predictions(raw: str) -> tuple[Path, Path | None]:
    """Return (predictions_path, run_dir_or_None).

    Accepts a .json file or a run folder containing predictions.json.
    """
    p = Path(raw)
    if p.is_dir():
        candidate = p / "predictions.json"
        if not candidate.exists():
            raise FileNotFoundError(f"No predictions.json in {p}")
        return candidate, p
    return p, None


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

def run_eval(predictions: list[dict], ground_truth: list[dict], data_dir: str = "mock_data") -> dict:
    retrieval = f2_macro(predictions, ground_truth)
    answer = answer_accuracy_score(predictions, ground_truth)
    execution = execution_accuracy_score(predictions, ground_truth, data_dir=data_dir)
    weighted = (
        0.5 * retrieval["macro_f2"]
        + 0.25 * answer["accuracy"]
        + 0.25 * execution["accuracy"]
    )
    return {
        "weighted_score": round(weighted, 4),
        "retrieval_f2_macro": retrieval["macro_f2"],
        "answer_accuracy": answer["accuracy"],
        "execution_accuracy": execution["accuracy"],
        "detail": {"retrieval": retrieval, "answer": answer, "execution": execution},
    }


def build_debug(
    predictions: list[dict],
    ground_truth: list[dict],
    data_dir: str = "mock_data",
    tolerance: float = 0.01,
) -> list[dict]:
    """Per-question merged view of predictions vs ground truth for easy debugging."""
    gt_by_id = {g["id"]: g for g in ground_truth}
    ret_by_id = {q["id"]: q["f2"] for q in f2_macro(predictions, ground_truth)["per_question"]}
    rows = []
    for pred in predictions:
        qid = pred["id"]
        gt = gt_by_id.get(qid, {})
        gold_ans = gt.get("answer")
        pred_ans = pred.get("answer")
        pred_f = _to_float(pred_ans)
        gold_f = _to_float(gold_ans)
        ans_ok = answer_accuracy(pred_f, gold_f, tolerance) if pred_f is not None and gold_f is not None else False
        exec_result, exec_err = run_pandas_code(pred.get("pandas_query", ""), data_dir)
        exec_ok = bool(
            not exec_err
            and exec_result is not None
            and gold_f is not None
            and answer_accuracy(exec_result, gold_f, tolerance)
        )
        rows.append({
            "id": qid,
            "question": gt.get("question") or pred.get("question", ""),
            "answer_correct": ans_ok,
            "pred_answer": pred_ans,
            "gold_answer": gold_ans,
            "exec_correct": exec_ok,
            "exec_result": exec_result,
            "exec_error": exec_err,
            "retrieval_f2": ret_by_id.get(qid),
            "pred_docs": pred.get("relevant_docs", []),
            "gold_docs": gt.get("relevant_docs", []),
            "pandas_query": pred.get("pandas_query", ""),
        })
    return rows


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def format_report(results: dict) -> str:
    buf = io.StringIO()
    buf.write("\n" + "=" * 55 + "\n")
    buf.write("  EVALUATION REPORT\n")
    buf.write("=" * 55 + "\n")
    buf.write(f"  Weighted Score (competition): {results['weighted_score']:.4f}\n")
    buf.write(f"  Table Retrieval F2 macro  :  {results['retrieval_f2_macro']:.4f}  (×0.50)\n")
    buf.write(f"  Answer Accuracy           :  {results['answer_accuracy']:.4f}  (×0.25)\n")
    buf.write(f"  Execution Accuracy        :  {results['execution_accuracy']:.4f}  (×0.25)\n")
    buf.write("=" * 55 + "\n")

    buf.write("\n--- Retrieval per question ---\n")
    for q in results["detail"]["retrieval"]["per_question"]:
        buf.write(f"  Q{q['id']}: F2={q['f2']:.4f}\n")

    buf.write("\n--- Answer per question ---\n")
    for q in results["detail"]["answer"]["per_question"]:
        status = "✓" if q["correct"] else "✗"
        buf.write(f"  Q{q['id']}: {status}  pred={q['pred']}  gold={q['gold']}\n")

    buf.write("\n--- Execution per question ---\n")
    for q in results["detail"]["execution"]["per_question"]:
        status = "✓" if q["correct"] else "✗"
        err = f"  ERR: {str(q.get('error') or '')[:60]}" if not q["correct"] else ""
        buf.write(f"  Q{q['id']}: {status}  result={q.get('result')}{err}\n")
    buf.write("\n")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Score tabular agent predictions")
    parser.add_argument("--predictions", default=None,
                        help="Predictions JSON file or run folder (default: self-check with ground truth)")
    parser.add_argument("--ground-truth", default=None,
                        help="Ground truth JSON (default: mock_data/benchmark/all/answers.json)")
    parser.add_argument("--data-dir", default="mock_data",
                        help="Root dir containing data/ subfolder with CSVs")
    args = parser.parse_args()

    gt_path = Path(args.ground_truth) if args.ground_truth else GROUND_TRUTH_PATH
    ground_truth = load_json(gt_path)

    run_dir: Path | None = None
    if args.predictions:
        pred_file, run_dir = _resolve_predictions(args.predictions)
        predictions = load_json(pred_file)
    else:
        predictions = ground_truth
        print("[INFO] No --predictions given. Self-check with ground truth (expect score=1.0).")

    scores = run_eval(predictions, ground_truth, data_dir=args.data_dir)

    # If predictions came from a run folder, write scores + debug back into it
    if run_dir:
        _save_json(run_dir / "scores.json", scores)
        _save_json(run_dir / "debug.json", build_debug(predictions, ground_truth, args.data_dir))
        (run_dir / "report.txt").write_text(format_report(scores), encoding="utf-8")
        print(f"Scores saved → {run_dir}/")

    print(format_report(scores))


if __name__ == "__main__":
    main()
