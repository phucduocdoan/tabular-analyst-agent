from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from agents.tabular_agent.helpers import parse_execute_python_result
from agents.tabular_agent.pandas_solver.prompt import get_repl_system
from agents.tabular_agent.pandas_solver.state import SolveState
from agents.tabular_agent.pandas_solver.helpers.grounding import (
    build_solve_context,
    format_solve_context,
    parse_profile_payload,
    summarize_solve_context,
)
from agents.tabular_agent.pandas_solver.helpers.guards import guard_result
from agents.tabular_agent.pandas_solver.helpers.profile import profile_file_core
from config import settings
from tools.sandbox import execute_python_code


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
    """Profile every table, build grounded schema context for the REPL loop."""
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


def make_repl_loop_node(model, max_steps: int) -> Callable:
    """REPL loop: LLM calls run_code iteratively, sees stdout each step, self-corrects."""
    async def repl_loop_node(state: SolveState) -> dict:
        schema_mode = state.get("schema_mode", "general")
        context_text = state.get("context_text", "")
        question = state["question"]
        session_id = state["session_id"]

        system_text = get_repl_system(schema_mode=schema_mode, context_text=context_text)

        run_code_tool = {
            "name": "run_code",
            "description": "Execute a Python snippet in the persistent sandbox. Returns stdout and result.",
            "parameters": {
                "type": "object",
                "properties": {"code": {"type": "string", "description": "Python code to run"}},
                "required": ["code"],
            },
        }

        # Force the LLM to call the tool ("any" for Gemini, "required" for OpenAI-compat)
        tool_choice = "any" if settings.llm_backend == "gemini" else "required"
        bound = model.bind_tools([run_code_tool], tool_choice=tool_choice)

        messages: list[Any] = [SystemMessage(content=system_text), HumanMessage(content=question)]
        last_payload: dict | None = None
        last_code: str = ""

        for _ in range(max_steps):
            response = await bound.ainvoke(messages)
            messages.append(response)

            tool_calls = getattr(response, "tool_calls", []) or []
            if not tool_calls:
                break

            for tc in tool_calls:
                code = tc["args"].get("code", "")
                raw = await execute_python_code(session_id, code)
                payload = json.loads(raw)
                if payload.get("has_result"):
                    last_payload = payload
                    last_code = code

                stdout = (payload.get("stdout") or "")[:settings.max_execute_python_stdout_chars]
                stderr = (payload.get("stderr") or "")[:500]
                result_line = f"\nresult = {payload['result']!r}" if payload.get("has_result") else ""
                err_line = f"\n[stderr] {stderr}" if stderr else ""
                messages.append(ToolMessage(
                    content=stdout + result_line + err_line,
                    tool_call_id=tc["id"],
                ))

            if last_payload is not None:
                break

        if last_payload is None:
            return {"error": "repl_loop: no result produced after all steps", "payload": None, "attempt": 1}
        return {"payload": last_payload, "code": last_code, "error": None, "attempt": 1}

    return repl_loop_node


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
    """Fail-fast when every file profile failed; otherwise proceed to REPL loop."""
    if not state.get("has_any_profile", True):
        return "end"
    return "repl_loop"
