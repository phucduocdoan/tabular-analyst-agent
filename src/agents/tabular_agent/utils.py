from __future__ import annotations

import json
import re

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


_ROOTS = "home|tmp|var|usr|opt|srv|mnt|workspaces?|app|data|Users|etc|proc|sys|private|Volumes|media|run|nix"
_ABS_PATH = re.compile(
    r"""(?P<q>["'])(?P<qp>/[^"'\n]*/[^"'\n]*|[A-Za-z]:\\[^"'\n]*)(?P=q)"""  # quoted path: whole
    rf"|(?<![\w.)\]/])(?P<bare>/root(?:/[\w.\-@+]+)*/?|/(?:{_ROOTS})(?:/[\w.\-@+]+)+/?)"  # bare path under a real root
    # Known limits: a bare path containing a space is cut at the space; a quoted "/api/x" string is scrubbed too.
    r"|(?<!\w)(?P<win>[A-Za-z]:\\(?:[^\s\\\"']+\\)*[^\s\\\"']*)"  # bare Windows path
)


def scrub_paths(text: str) -> str:
    """Hide local absolute paths from UI/API output: workspace files become <workspace>/name, others <path>/name."""
    def clean(raw: str) -> str:
        p = raw.replace("\\", "/").rstrip("/")
        if re.fullmatch(r"/(?:home|Users)/[^/]+|/root", p):  # bare home dir: hide the username
            return "<path>"
        ws = re.search(r"/workspaces/[^/]+/(.*)", p)
        return "<workspace>/" + ws.group(1) if ws else "<path>/" + p.rsplit("/", 1)[-1]

    def repl(m: re.Match) -> str:
        if m.group("qp") is not None:
            return m.group("q") + clean(m.group("qp")) + m.group("q")
        return clean(m.group("bare") or m.group("win"))

    return _ABS_PATH.sub(repl, text)
