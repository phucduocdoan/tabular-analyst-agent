from __future__ import annotations

import json

from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage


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


def compact_messages(
    messages: list[BaseMessage],
    *,
    max_turns: int,
    max_tool_chars: int,
    max_stdout_chars: int,
) -> list[BaseMessage]:
    """Return a bounded prompt copy while leaving checkpoint messages untouched."""
    if not messages:
        return []

    selected = _select_recent_turns(messages, max(max_turns, 1))
    return [
        _compact_tool_message(
            msg,
            max_tool_chars=max_tool_chars,
            max_stdout_chars=max_stdout_chars,
        )
        for msg in selected
    ]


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


def _compact_tool_message(
    msg: BaseMessage,
    *,
    max_tool_chars: int,
    max_stdout_chars: int,
) -> BaseMessage:
    if not isinstance(msg, ToolMessage) or not isinstance(msg.content, str):
        return msg

    content = msg.content
    tool_name = getattr(msg, "name", "") or ""
    if tool_name == "execute_python":
        compacted = _compact_execute_python_result(content, max_stdout_chars)
    elif len(content) > max_tool_chars:
        compacted = _truncate_text(content, max_tool_chars, "tool result")
    else:
        compacted = content

    if compacted == content:
        return msg
    return msg.model_copy(update={"content": compacted}, deep=True)


def _compact_execute_python_result(content: str, max_stdout_chars: int) -> str:
    payload = parse_execute_python_result(content)
    if payload is None:
        return content

    changed = False
    compacted = dict(payload)
    for key in ("stdout", "stderr"):
        value = compacted.get(key)
        if isinstance(value, str) and len(value) > max_stdout_chars:
            compacted[key] = _truncate_text(value, max_stdout_chars, key)
            changed = True

    return json.dumps(compacted, ensure_ascii=False) if changed else content


def _truncate_text(text: str, max_chars: int, label: str) -> str:
    if max_chars <= 0:
        kept = ""
    else:
        kept = text[:max_chars]
    return (
        f"{kept}\n\n"
        f"[truncated {label}: original_length={len(text)} chars, "
        f"kept={len(kept)} chars]"
    )
