from __future__ import annotations

import json

from langchain_core.messages import BaseMessage, HumanMessage


def get_last_human_content(messages) -> str:
    """Return the string content of the last HumanMessage, or empty string."""
    last = next((m for m in reversed(messages) if isinstance(m, HumanMessage)), None)
    return str(last.content) if last else ""


def parse_execute_python_result(content: str) -> dict | None:
    """Parse execute_python JSON payload; returns None if unparseable."""
    try:
        payload = json.loads(content or "")
    except (json.JSONDecodeError, TypeError):
        return None
    return payload if isinstance(payload, dict) else None


def compact_messages(messages: list[BaseMessage], *, max_turns: int) -> list[BaseMessage]:
    """Return the last N conversation turns as-is (no per-message truncation)."""
    if not messages:
        return []
    return _select_recent_turns(messages, max(max_turns, 1))


def _select_recent_turns(messages: list[BaseMessage], max_turns: int) -> list[BaseMessage]:
    turns: list[list[BaseMessage]] = []
    current: list[BaseMessage] = []

    for msg in messages:
        if isinstance(msg, HumanMessage) and current:
            turns.append(current)
            current = [msg]
        else:
            current.append(msg)

    if current:
        turns.append(current)

    return [msg for turn in turns[-max_turns:] for msg in turn]


def message_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text" and block.get("text"):
                    parts.append(str(block["text"]))
                elif block.get("text"):
                    parts.append(str(block["text"]))
            elif isinstance(block, str):
                parts.append(block)
        return "".join(parts)
    return str(content or "")
