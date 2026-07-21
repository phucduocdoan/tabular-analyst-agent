"""Batch Runner: questions → parse → retrieve → generate+retry (sandbox) → predictions.json"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import uuid
from pathlib import Path

from agents.tabular_agent.agent import TabularAgent
from modules.code.generator import generate_pandas_query
from modules.rag.parser.llm_parser import parse_query
from modules.rag.retriever.hybrid import load_bm25_retriever, load_hybrid_retriever
from tools.sandbox import execute_python_code, session_dir


def _make_executable(code: str) -> str:
    stripped = code.strip()
    if "result" in stripped:
        return stripped
    parts = [p.strip() for p in stripped.split(";") if p.strip()]
    if not parts:
        return stripped
    parts[-1] = f"result = {parts[-1]}"
    return "; ".join(parts)


async def _run_in_sandbox(code: str, tables, data_dir: str) -> tuple[float | None, str | None]:
    """Execute generated code in subprocess sandbox, returning (result, error)."""
    sid = f"runner_{uuid.uuid4().hex[:12]}"
    workspace = session_dir(sid)
    data_subdir = workspace / "data"
    data_subdir.mkdir(exist_ok=True)
    for t in tables:
        src = Path(data_dir) / t.csv_path
        dst = workspace / t.csv_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.exists():
            shutil.copy(src, dst)
    try:
        raw = await execute_python_code(sid, _make_executable(code))
        payload = json.loads(raw)
        if payload["exit_code"] == 0:
            stdout = payload.get("stdout", "").strip()
            try:
                return float(stdout), None
            except ValueError:
                return None, f"stdout not float: {stdout[:100]}"
        return None, payload.get("stderr", "")[:500]
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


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
        from modules.rag.retriever.hybrid import load_general_retriever
        retriever = load_general_retriever(catalog_path)
    elif mode == "fast":
        retriever = load_bm25_retriever(catalog_path)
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
            relevant_tables = [f"{t.doc_id}|0" for t in tables]
            csv_path = tables[0].csv_path if tables else ""

            pandas_query = ""
            result: float | None = None

            try:
                if mode == "agent":
                    agent = TabularAgent(
                        session_id=f"pipeline_{uuid.uuid4().hex[:12]}",
                        schema_mode=schema_mode,
                    )
                    result, last_code = await agent.run(question, tables, data_dir)
                    pandas_query = last_code or ""
                else:
                    pandas_query = await asyncio.to_thread(
                        generate_pandas_query, question, tables, data_dir, None, schema_mode
                    )
                    result, error = await _run_in_sandbox(pandas_query, tables, data_dir)
                    if error:
                        print(f"[Q{qid}] retry: {error[:80]}")
                        pandas_query = await asyncio.to_thread(
                            generate_pandas_query, question, tables, data_dir, error[:500], schema_mode
                        )
                        result, error = await _run_in_sandbox(pandas_query, tables, data_dir)
                        if error:
                            print(f"[Q{qid}] retry failed: {error[:80]}")
                    if result is None and mode == "hybrid":
                        print(f"[Q{qid}] fast failed, falling back to agent")
                        agent = TabularAgent(
                            session_id=f"pipeline_{uuid.uuid4().hex[:12]}",
                            schema_mode=schema_mode,
                        )
                        agent_result, agent_code = await agent.run(question, tables, data_dir)
                        if agent_result is not None:
                            result = agent_result
                            pandas_query = agent_code or pandas_query
            except Exception as exc:
                print(f"[Q{qid}] error: {exc}")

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
    asyncio.run(run_batch(
        args.questions, args.catalog, args.data_dir, args.output,
        args.concurrency, args.mode, args.schema_mode, args.retriever_mode,
    ))


if __name__ == "__main__":
    _cli()
