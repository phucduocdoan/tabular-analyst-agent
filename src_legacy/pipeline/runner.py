"""F-51 · Batch Runner.

CLI: questions → parse → retrieve (hybrid) → generate+retry → run → predictions.json
Async with semaphore for parallel LLM calls.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from agents.analysis_agent import run_analysis_agent
from eval.score_execution import _make_executable, run_pandas_code
from modules.execution.code_generator import generate_pandas_query
from modules.retrieval.competition.parser import parse_query
from modules.retrieval.competition.retriever import load_hybrid_retriever


async def run_batch(
    questions_path: str,
    catalog_path: str,
    data_dir: str = "mock_data",
    output_path: str | None = None,
    concurrency: int = 5,
    mode: str = "hybrid",
    schema_mode: str = "general",
    retriever_mode: str = "competition",
) -> list[dict]:
    questions = json.loads(Path(questions_path).read_text(encoding="utf-8"))
    if retriever_mode == "general":
        from modules.retrieval.general.retriever import load_general_retriever
        retriever = load_general_retriever(catalog_path)
    else:
        retriever = load_hybrid_retriever(catalog_path)
    sem = asyncio.Semaphore(concurrency)
    predictions: list[dict | None] = [None] * len(questions)

    async def process(idx: int, item: dict) -> None:
        async with sem:
            qid = item["id"]
            question = item["question"]

            if retriever_mode == "general":
                tables = retriever.retrieve(question, top_k=5)
            else:
                parsed = parse_query(question)
                tables = retriever.retrieve(parsed, top_k=5)
            relevant_docs = [t.doc_id for t in tables]

            pandas_query = ""
            result: float | None = None

            try:
                if mode == "agent":
                    result, last_code = await run_analysis_agent(question, tables, data_dir, schema_mode)
                    pandas_query = last_code or ""
                else:  # fast or hybrid
                    pandas_query = await asyncio.to_thread(
                        generate_pandas_query, question, tables, data_dir, None, schema_mode
                    )
                    result, error = run_pandas_code(_make_executable(pandas_query), data_dir)
                    if error:
                        print(f"[Q{qid}] retry: {error[:80]}")
                        pandas_query = await asyncio.to_thread(
                            generate_pandas_query, question, tables, data_dir, error[:500], schema_mode
                        )
                        result, error = run_pandas_code(_make_executable(pandas_query), data_dir)
                        if error:
                            print(f"[Q{qid}] retry failed: {error[:80]}")
                    if result is None and mode == "hybrid":
                        print(f"[Q{qid}] fast failed, falling back to agent")
                        agent_result, agent_code = await run_analysis_agent(question, tables, data_dir, schema_mode)
                        if agent_result is not None:
                            result = agent_result
                            pandas_query = agent_code or pandas_query
            except Exception as exc:
                print(f"[Q{qid}] error: {exc}")

            status = f"answer={result}" if result is not None else "answer=None"
            print(f"[Q{qid}] docs={relevant_docs[:2]} {status}")

            predictions[idx] = {
                "id": qid,
                "relevant_docs": relevant_docs,
                "pandas_query": pandas_query,
                "answer": result,
            }

    await asyncio.gather(*[process(i, item) for i, item in enumerate(questions)])

    result_list = [p for p in predictions if p is not None]
    if output_path:
        Path(output_path).write_text(
            json.dumps(result_list, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"Saved {len(result_list)} predictions → {output_path}")

    return result_list


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Batch runner: questions → predictions.json")
    parser.add_argument("--questions", required=True)
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--data-dir", default="mock_data")
    parser.add_argument("--output", default="predictions.json")
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--mode", choices=["fast", "agent", "hybrid"], default="hybrid")
    parser.add_argument("--schema-mode", choices=["general", "bctc"], default="general")
    parser.add_argument("--retriever-mode", choices=["competition", "general"], default="competition")
    args = parser.parse_args()
    asyncio.run(run_batch(args.questions, args.catalog, args.data_dir, args.output, args.concurrency, args.mode, args.schema_mode, args.retriever_mode))


if __name__ == "__main__":
    _cli()
