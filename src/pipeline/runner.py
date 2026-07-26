"""Batch Runner: questions → retrieve → TabularAgent → run folder.

Usage:
    # Auto-create run folder under runs/:
    python -m pipeline.runner \\
        --questions mock_data/benchmark/all/questions.json \\
        --catalog mock_data/catalogs/bctc.json

    # Explicit output file (legacy):
    python -m pipeline.runner --questions ... --catalog ... --output predictions.json

Run folder layout:
    runs/<timestamp>_<mode>_<questions_stem>/
        predictions.json
        meta.json
"""
from __future__ import annotations

import argparse
import asyncio

from dotenv import find_dotenv, load_dotenv
load_dotenv(find_dotenv(), override=True)
import json
import os
import uuid
from datetime import datetime
from pathlib import Path

from agents.tabular_agent.agent import TabularAgent
from config import settings
from rag.retriever.inmemory import load_inmemory_retriever

RUNS_DIR = Path("runs")


def _make_run_dir(schema_mode: str, questions_path: str) -> Path:
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    stem = Path(questions_path).stem
    run_dir = RUNS_DIR / f"{timestamp}_{schema_mode}_{stem}"
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


async def run_batch(
    questions_path: str,
    catalog_path: str,
    data_dir: str = "mock_data",
    output_path: str | None = None,
    concurrency: int = 5,
    schema_mode: str = "general",
    retriever_mode: str = "competition",
) -> list[dict]:
    questions = json.loads(Path(questions_path).read_text(encoding="utf-8"))

    schema_mode = "general" if retriever_mode == "general" else "bctc"
    retriever = load_inmemory_retriever(catalog_path, schema_mode=schema_mode)

    sem = asyncio.Semaphore(concurrency)
    debug = os.environ.get("AGENT_DEBUG") == "1"
    predictions: list[dict | None] = [None] * len(questions)

    async def process(idx: int, item: dict) -> None:
        async with sem:
            qid = item["id"]
            question = item["question"]

            tables = retriever.retrieve(question, top_k=settings.retrieval_top_k)
            kept_tables = tables

            pandas_query = ""
            result: float | None = None

            try:
                agent = TabularAgent(
                    session_id=f"pipeline_{uuid.uuid4().hex[:12]}",
                    schema_mode=schema_mode,
                    workflow_mode="competition",
                )
                result, last_code, kept_tables = await agent.run(
                    question, tables, data_dir, debug=debug,
                )
                pandas_query = last_code or ""
            except Exception as exc:
                print(f"[Q{qid}] error: {exc}")

            final_tables = kept_tables or tables
            relevant_docs = [t.doc_id for t in final_tables]
            relevant_tables = [f"{t.doc_id}|0" for t in final_tables]
            csv_path = final_tables[0].csv_path if final_tables else ""

            print(f"[Q{qid}] docs={relevant_docs[:2]} answer={result}")

            predictions[idx] = {
                "id": qid,
                "question": question,
                "relevant_docs": relevant_docs,
                "relevant_tables": relevant_tables,
                "pandas_query": pandas_query,
                "csv_path": csv_path,
                "answer": result,
            }

    await asyncio.gather(*[process(i, item) for i, item in enumerate(questions)])
    result_list = [p for p in predictions if p is not None]

    # Determine where to save
    if output_path and output_path.endswith(".json"):
        # Legacy: direct file output
        Path(output_path).write_text(
            json.dumps(result_list, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"Saved {len(result_list)} predictions → {output_path}")
    else:
        # Run folder (auto-named or explicit directory)
        run_dir = Path(output_path) if output_path else _make_run_dir(schema_mode, questions_path)
        run_dir.mkdir(parents=True, exist_ok=True)

        pred_file = run_dir / "predictions.json"
        pred_file.write_text(json.dumps(result_list, ensure_ascii=False, indent=2), encoding="utf-8")

        meta = {
            "timestamp": datetime.now().isoformat(),
            "schema_mode": schema_mode,
            "retriever_mode": retriever_mode,
            "concurrency": concurrency,
            "questions": questions_path,
            "catalog": catalog_path,
            "data_dir": data_dir,
        }
        (run_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Saved {len(result_list)} predictions → {run_dir}/")
        print(f"Score with: python -m eval.run_eval --predictions {run_dir}/")

    return result_list


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Batch runner: questions → predictions")
    parser.add_argument("--questions", required=True)
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--data-dir", default="mock_data")
    parser.add_argument("--output", default=None,
                        help="Output file (.json) or run folder (default: auto runs/<timestamp>/)")
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--schema-mode", choices=["general", "bctc"], default="general")
    parser.add_argument("--retriever-mode", choices=["competition", "general"], default="competition")
    args = parser.parse_args()
    asyncio.run(run_batch(
        args.questions, args.catalog, args.data_dir, args.output,
        args.concurrency, args.schema_mode, args.retriever_mode,
    ))


if __name__ == "__main__":
    _cli()
