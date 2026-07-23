"""Run full eval against mock data.

Usage:
    python -m eval.run_eval
    python -m eval.run_eval --predictions path/to/predictions.json
"""

import json
import argparse
from pathlib import Path

from eval.score_retrieval import f2_macro
from eval.score_answer import answer_accuracy_score
from eval.score_execution import execution_accuracy_score

MOCK_DIR = Path("mock_data")
GROUND_TRUTH_PATH = MOCK_DIR / "answers_groundtruth.json"


def load_json(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def run_eval(predictions: list[dict], ground_truth: list[dict], data_dir: str = "mock_data") -> dict:
    retrieval = f2_macro(predictions, ground_truth)
    answer = answer_accuracy_score(predictions, ground_truth)
    execution = execution_accuracy_score(predictions, ground_truth, data_dir=data_dir)

    # Weighted competition score: 50% retrieval + 25% answer + 25% execution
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
        "detail": {
            "retrieval": retrieval,
            "answer": answer,
            "execution": execution,
        },
    }


def print_report(results: dict) -> None:
    print("\n" + "=" * 55)
    print("  EVALUATION REPORT")
    print("=" * 55)
    print(f"  Weighted Score (competition): {results['weighted_score']:.4f}")
    print(f"  Table Retrieval F2 macro  :  {results['retrieval_f2_macro']:.4f}  (×0.50)")
    print(f"  Answer Accuracy           :  {results['answer_accuracy']:.4f}  (×0.25)")
    print(f"  Execution Accuracy        :  {results['execution_accuracy']:.4f}  (×0.25)")
    print("=" * 55)

    print("\n--- Retrieval per question ---")
    for q in results["detail"]["retrieval"]["per_question"]:
        print(f"  Q{q['id']}: F2={q['f2']:.4f}")

    print("\n--- Answer per question ---")
    for q in results["detail"]["answer"]["per_question"]:
        status = "✓" if q["correct"] else "✗"
        print(f"  Q{q['id']}: {status}  pred={q['pred']}  gold={q['gold']}")

    print("\n--- Execution per question ---")
    for q in results["detail"]["execution"]["per_question"]:
        status = "✓" if q["correct"] else "✗"
        err = f"  ERR: {str(q.get('error', ''))[:60]}" if not q["correct"] else ""
        print(f"  Q{q['id']}: {status}  result={q.get('result')}{err}")

    print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run eval against mock ground truth")
    parser.add_argument(
        "--predictions",
        default=None,
        help="Path to predictions JSON (default: use ground truth as perfect predictions)",
    )
    parser.add_argument("--data-dir", default="mock_data", help="Root dir for CSV paths in pandas_query")
    parser.add_argument("--ground-truth", default=None, help="Path to ground truth JSON (default: mock_data/answers_groundtruth.json)")
    args = parser.parse_args()

    ground_truth = load_json(args.ground_truth if args.ground_truth else GROUND_TRUTH_PATH)

    if args.predictions:
        predictions = load_json(args.predictions)
    else:
        # Self-check: use ground truth as predictions → expect perfect score
        predictions = ground_truth
        print("[INFO] No --predictions given. Running self-check with ground truth (expect score=1.0).")

    results = run_eval(predictions, ground_truth, data_dir=args.data_dir)
    print_report(results)


if __name__ == "__main__":
    main()
