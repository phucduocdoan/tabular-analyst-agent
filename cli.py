#!/usr/bin/env python3
"""Terminal streaming chat. Usage: uv run python cli.py /path/to/file.csv"""
from __future__ import annotations

import asyncio
import shutil
import sys
import uuid
from pathlib import Path

from langgraph.checkpoint.memory import MemorySaver

from agents.chat_agent import build_agent
from tools.sandbox import session_dir


DEBUG = False


async def chat(file_path: str) -> None:
    src = Path(file_path).resolve()
    if not src.exists():
        print(f"File not found: {src}", file=sys.stderr)
        sys.exit(1)

    session_id = uuid.uuid4().hex
    shutil.copy(src, session_dir(session_id) / src.name)

    checkpointer = MemorySaver()
    agent = build_agent(session_id, checkpointer)
    config = {"configurable": {"thread_id": session_id}, "recursion_limit": 100}

    print(f"File: {src.name}  |  session: {session_id[:8]}")
    print("Nhập câu hỏi (Ctrl+C hoặc 'exit' để thoát)\n")

    while True:
        try:
            user_input = input("Bạn: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nBye.")
            break

        if not user_input or user_input.lower() == "exit":
            break

        inputs = {"messages": [{"role": "user", "content": user_input}]}
        print("Agent: ", end="", flush=True)

        async for event in agent.astream_events(inputs, config=config, version="v2"):
            kind = event["event"]

            if DEBUG:
                print(f"\n[DBG] {kind} | name={event.get('name')} | data_keys={list(event.get('data',{}).keys())}", flush=True)
                if kind == "on_chat_model_stream":
                    chunk = event["data"].get("chunk")
                    print(f"      content={repr(chunk.content if chunk else None)}", flush=True)
                    print(f"      tool_call_chunks={getattr(chunk, 'tool_call_chunks', None)}", flush=True)
                elif kind == "on_chat_model_end":
                    out = event["data"].get("output")
                    print(f"      output.content={repr(getattr(out, 'content', None))}", flush=True)
                    print(f"      output.tool_calls={getattr(out, 'tool_calls', None)}", flush=True)
                    print(f"      output.additional_kwargs={getattr(out, 'additional_kwargs', {})}", flush=True)
                elif kind == "on_chat_model_start":
                    msgs = event["data"].get("messages", [[]])
                    for m in (msgs[0] if msgs else [])[:3]:
                        print(f"      input msg type={type(m).__name__} content={repr(getattr(m,'content',''))[:300]}", flush=True)
                elif kind == "on_chain_end" and event.get("name") == "LangGraph":
                    out = event["data"].get("output")
                    import json as _json
                    try:
                        msgs = out.get("messages", []) if isinstance(out, dict) else []
                        for m in msgs[-2:]:
                            print(f"      msg type={type(m).__name__} content={repr(getattr(m,'content',None))[:200]}", flush=True)
                    except Exception as ex:
                        print(f"      chain_end parse err: {ex}", flush=True)

            if kind == "on_chat_model_stream":
                chunk = event["data"]["chunk"]
                content = chunk.content
                if isinstance(content, list):
                    for block in content:
                        if not isinstance(block, dict):
                            continue
                        if block.get("type") == "text" and block.get("text"):
                            print(block["text"], end="", flush=True)
                        elif block.get("type") == "thinking" and block.get("thinking"):
                            print(f"\n[thinking] {block['thinking'][:120]}…", flush=True)
                elif isinstance(content, str) and content:
                    print(content, end="", flush=True)

            elif kind == "on_tool_start":
                print(f"\n[tool: {event.get('name')}] ", end="", flush=True)

            elif kind == "on_tool_end":
                print("[done]", flush=True)
                print("Agent: ", end="", flush=True)

            elif kind == "on_custom_event" and event.get("name") == "token":
                text = event.get("data", {}).get("text", "")
                if text:
                    print(text, end="", flush=True)

        print()  # newline after response


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: uv run python cli.py /path/to/file.csv [--debug]")
        sys.exit(1)
    DEBUG = "--debug" in sys.argv
    asyncio.run(chat(sys.argv[1]))
