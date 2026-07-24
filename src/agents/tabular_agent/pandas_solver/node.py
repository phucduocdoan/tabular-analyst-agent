from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from agents.tabular_agent.helpers import parse_execute_python_result
from agents.tabular_agent.pandas_solver.prompt import REPAIR_SUFFIX, get_codegen_system
from agents.tabular_agent.pandas_solver.state import SolveState
from agents.tabular_agent.pandas_solver.helpers.grounding import (
    build_solve_context,
    format_solve_context,
    parse_profile_payload,
    summarize_solve_context,
)
from agents.tabular_agent.pandas_solver.helpers.guards import guard_result
from agents.tabular_agent.pandas_solver.helpers.profile import profile_file_core
from agents.tabular_agent.pandas_solver.helpers.validation import validate_generated_code
from tools.sandbox import execute_python_code

_CODE_BLOCK = re.compile(r"```(?:python)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def _message_text(content: Any) -> str:
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
            else:
                parts.append(str(block))
        return "".join(parts)
    return str(content or "")


def _extract_python_code(text: str) -> str:
    match = _CODE_BLOCK.search(text)
    return match.group(1).strip() if match else text.strip()


def _profile_stdout(raw: str) -> str:
    payload = parse_execute_python_result(raw)
    if not payload:
        return raw
    if payload.get("exit_code") == 0:
        return str(payload.get("stdout") or "")
    return str(payload.get("stderr") or payload.get("stdout") or "")


def _execution_error(payload: dict | None) -> str:
    if not payload:
        return "Unparseable execute_python payload"
    stderr = str(payload.get("stderr") or "").strip()
    if stderr:
        return stderr
    stdout = str(payload.get("stdout") or "").strip()
    return f"No result produced. stdout: {stdout[:500]}" if stdout else "No result produced"


def make_profile_and_ground_node(profile_cache: dict[str, str]) -> Callable:
    """Profile every table, build grounded schema context for codegen."""
    async def profile_and_ground_node(state: SolveState) -> dict:
        session_id = state["session_id"]
        schema_mode = state.get("schema_mode", "general")
        tables = state.get("tables") or []

        profiled: list[tuple[str, dict | None]] = []
        errors: list[str] = []
        for table in tables:
            csv_path = table["csv_path"] if isinstance(table, dict) else table.csv_path
            raw = await profile_file_core(session_id, csv_path, profile_cache, schema_mode=schema_mode)
            profile = parse_profile_payload(raw)
            if profile is None:
                errors.append(f"profile_failed: {csv_path}: {_profile_stdout(raw)[:300]}")
            profiled.append((csv_path, profile))

        solve_context = build_solve_context(state["question"], profiled, schema_mode=schema_mode)
        has_any_profile = any(p is not None for _, p in profiled)
        result: dict = {
            "context_text": format_solve_context(solve_context),
            "allowed_paths": list(solve_context.get("allowed_csv_paths") or []),
            "profile_errors": errors,
            "has_any_profile": has_any_profile,
            "attempt": 0,
            "debug": {"solve_context": summarize_solve_context(solve_context)},
        }
        if not has_any_profile:
            first_raw = (errors or ["unknown"])[0]
            first_err = first_raw.removeprefix("profile_failed: ")
            result["error"] = f"all_profiles_failed: {first_err}"
        return result
    return profile_and_ground_node


def make_codegen_node(model) -> Callable:
    """Generate (or regenerate) full Pandas script."""
    async def codegen_node(state: SolveState) -> dict:
        system = get_codegen_system(state.get("schema_mode", "general"))
        user = "Grounded schema context:\n\n" + (state.get("context_text") or "")
        user += f"\n\nCâu hỏi: {state['question']}"
        prev_error = state.get("error")
        if prev_error:
            user += REPAIR_SUFFIX.format(
                previous_code=state.get("code") or "",
                previous_error=prev_error,
            )
        response = await model.ainvoke([SystemMessage(content=system), HumanMessage(content=user)])
        code = _extract_python_code(_message_text(response.content))
        return {
            "code": code,
            "attempt": state.get("attempt", 0) + 1,
            "error": None,
        }
    return codegen_node


def validate_code_node(state: SolveState) -> dict:
    """AST validation — writes error into state if unsafe/malformed."""
    validation = validate_generated_code(state.get("code") or "", state.get("allowed_paths") or [])
    if validation.ok:
        return {}
    return {"error": validation.error, "payload": None, "result": None}


def make_execute_code_node() -> Callable:
    """Run code in sandbox (skipped if validate_code_node already set an error)."""
    async def execute_code_node(state: SolveState) -> dict:
        if state.get("error"):
            return {}
        raw = await execute_python_code(state["session_id"], state.get("code") or "")
        payload = parse_execute_python_result(raw)
        return {"payload": payload}
    return execute_code_node


def validate_result_node(state: SolveState) -> dict:
    """Guard sandbox output; expose result or promote guard error."""
    if state.get("error"):
        return {}
    guarded = guard_result(state.get("payload"))
    if guarded.ok:
        return {
            "result": guarded.result,
            "evidence": guarded.evidence,
            "source_files": state.get("allowed_paths") or [],
            "error": None,
        }
    err = guarded.error or _execution_error(state.get("payload"))
    return {"error": err, "result": None}


def route_after_profile(state: SolveState) -> str:
    """Fail-fast when every file profile failed; otherwise proceed to codegen."""
    if not state.get("has_any_profile", True):
        return "end"
    return "codegen"


def make_route_after_validate_result(max_retries: int) -> Callable:
    """Loop back to codegen (repair) or stop."""
    def route(state: SolveState) -> str:
        if state.get("error") and state.get("attempt", 0) <= max_retries:
            return "codegen"
        return "end"
    return route
