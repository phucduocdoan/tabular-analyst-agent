#!/usr/bin/env python3
"""Terminal streaming chat. Usage: uv run python cli.py file1.csv [file2.csv ...] [--debug]"""
from __future__ import annotations

import asyncio
import json
import shutil
import sys
import uuid
from pathlib import Path

# Load .env into os.environ before any LangSmith-sensitive imports
from dotenv import find_dotenv, load_dotenv
load_dotenv(find_dotenv(), override=True)

sys.path.insert(0, str(Path(__file__).parent / "src"))

from langgraph.checkpoint.memory import MemorySaver

from agents.tabular_agent.agent import TabularAgent
from rag.catalog.general import GeneralCatalogBuilder
from rag.retriever.inmemory import InMemoryHybridRetriever
from tools.sandbox import session_dir, stage_profiler, stage_workspace_file


def _indent(text: str, prefix: str = "    ") -> str:
    return "\n".join(f"{prefix}{line}" if line else prefix.rstrip() for line in text.splitlines())


def _print_tool_input(name: str, value) -> None:
    if not value:
        return

    print("    input:")
    if name == "execute_python" and isinstance(value, dict) and value.get("code"):
        print("      code:")
        print(_indent(str(value["code"]), "        "))
        rest = {k: v for k, v in value.items() if k != "code"}
        if rest:
            print("      args:")
            print(_indent(json.dumps(rest, ensure_ascii=False, indent=2, default=str), "        "))
    else:
        print(_indent(json.dumps(value, ensure_ascii=False, indent=2, default=str), "      "))


def _print_tool_result(content: str, raw: str | None = None, debug: bool = False) -> None:
    if not content:
        return

    try:
        payload = json.loads(content)
    except (TypeError, json.JSONDecodeError):
        print(_indent(content, "    "))
        return

    if not isinstance(payload, dict):
        print(_indent(json.dumps(payload, ensure_ascii=False, indent=2, default=str), "    "))
        return

    for key in ("stdout", "stderr"):
        value = str(payload.get(key) or "").rstrip()
        if value:
            print(f"    {key}:")
            print(_indent(value, "      "))

    known_keys = {"stdout", "stderr", "exit_code"}
    extra = {k: v for k, v in payload.items() if k not in known_keys}
    if extra:
        print(_indent(json.dumps(extra, ensure_ascii=False, indent=2, default=str), "    "))

    if "exit_code" in payload:
        print(f"    exit_code: {payload['exit_code']}")

    if debug and raw and raw != content:
        print("    raw:")
        print(_indent(raw, "      "))


def _build_session_retriever(workspace: Path, mode: str):
    """Build an in-memory hybrid retriever over staged files. General mode only."""
    if mode != "general":
        print("(bctc mode: retriever disabled, dùng file staged trực tiếp)")
        return None

    print("Đang build catalog…")
    catalog = GeneralCatalogBuilder().build(str(workspace))
    if not catalog:
        return None
    retriever = InMemoryHybridRetriever(catalog, schema_mode=mode)

    async def retrieve_fn(queries: list[str], hyde_text: str | None, top_k: int):
        return retriever.retrieve_multi(queries, hyde_text, top_k)

    return retrieve_fn


async def chat(
    file_paths: list[str],
    mode: str = "general",
    debug: bool = False,
    workflow_mode: str = "chat",
) -> None:
    files = [Path(p).resolve() for p in file_paths]
    for f in files:
        if not f.exists():
            print(f"File not found: {f}", file=sys.stderr)
            sys.exit(1)

    session_id = uuid.uuid4().hex
    workspace = session_dir(session_id)

    data_dir = workspace / "data"
    data_dir.mkdir(exist_ok=True)
    for f in files:
        stage_workspace_file(f, data_dir / f.name)
    stage_profiler(workspace)

    file_list = "\n".join(f"- data/{f.name}" for f in files)
    print(f"Files: {', '.join(f.name for f in files)}  |  session: {session_id[:8]}")

    retrieve_fn = _build_session_retriever(workspace, mode)

    print("Nhập câu hỏi (Ctrl+C hoặc 'exit' để thoát)\n")

    agent = TabularAgent(
        session_id=session_id,
        schema_mode=mode,
        checkpointer=MemorySaver(),
        retrieve_fn=retrieve_fn,
        workflow_mode=workflow_mode,
    )
    thread_id = session_id
    first_turn = True

    try:
        while True:
            try:
                user_input = input("Bạn: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nBye.")
                break

            if not user_input or user_input.lower() == "exit":
                break

            # Inject file context on the first turn so agent knows what's in workspace
            if first_turn and files:
                message = f"Files CSV có sẵn trong workspace:\n{file_list}\n\n{user_input}"
                first_turn = False
            else:
                message = user_input

            print("Agent:", flush=True)
            current_source: str | None = None

            async for event in agent.stream(message, thread_id=thread_id, debug=debug):
                kind = event["event"]

                if kind == "node_start":
                    node = event.get("node", "")
                    print(f"  [{node}…]", flush=True)

                elif kind == "token":
                    source = event.get("source") or "model"
                    if source != current_source:
                        if current_source is not None:
                            print(flush=True)
                        print(f"  [{source}] ", end="", flush=True)
                        current_source = source
                    print(event["text"], end="", flush=True)

                elif kind == "tool_start":
                    if current_source is not None:
                        print(flush=True)
                        current_source = None
                    name = event.get("name", "")
                    print(f"  [tool_start:{name}]", flush=True)
                    _print_tool_input(name, event.get("input"))

                elif kind == "tool_result":
                    if current_source is not None:
                        print(flush=True)
                        current_source = None
                    name = event.get("name", "")
                    print(f"  [tool_result:{name}]", flush=True)
                    _print_tool_result(
                        event.get("content", ""),
                        raw=event.get("raw"),
                        debug=debug,
                    )

                elif kind == "debug" and debug:
                    if current_source is not None:
                        print(flush=True)
                        current_source = None
                    node = event.get("node", "")
                    print(f"  [debug:{node}]")
                    print(_indent(json.dumps(event.get("debug"), ensure_ascii=False, indent=2, default=str), "    "))

                elif kind == "done":
                    break

            if current_source is not None:
                print()
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="CSV chat agent CLI")
    parser.add_argument("files", nargs="+", help="CSV/XLSX files to analyse")
    parser.add_argument("--mode", choices=["bctc", "general"], default="general")
    parser.add_argument("--workflow-mode", choices=["chat", "competition"], default="chat")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    asyncio.run(chat(args.files, mode=args.mode, debug=args.debug, workflow_mode=args.workflow_mode))
