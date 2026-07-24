from __future__ import annotations

from typing import Annotated, Any, TypedDict


def _merge_debug(left: dict, right: dict) -> dict:
    return {**(left or {}), **(right or {})}


class SolveState(TypedDict, total=False):
    session_id: str
    question: str
    schema_mode: str
    tables: list[dict]              # [{csv_path, ...}] — input from orchestrator

    # populated by profile_and_ground_node
    context_text: str
    allowed_paths: list[str]
    profile_errors: list[str]

    # code loop
    code: str | None
    attempt: int
    error: str | None
    payload: dict | None
    result: Any

    debug: Annotated[dict[str, Any], _merge_debug]
