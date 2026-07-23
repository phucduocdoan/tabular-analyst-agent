from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from agents.tabular_agent.helpers import parse_execute_python_result
from agents.tabular_agent.prompt import get_codegen_rules
from agents.tabular_agent.tools.quick_solve.grounding import (
    build_solve_context,
    format_solve_context,
    parse_profile_payload,
    summarize_solve_context,
)
from agents.tabular_agent.tools.profile import profile_file_core
from agents.tabular_agent.tools.quick_solve.guards import guard_result
from agents.tabular_agent.tools.quick_solve.validation import validate_generated_code
from llm.factory import get_catalog_llm
from schemas.retrieval import RetrievedTable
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
    if match:
        return match.group(1).strip()
    return text.strip()


def _execution_error(payload: dict | None) -> str:
    if not payload:
        return "Unparseable execute_python payload"
    stderr = str(payload.get("stderr") or "").strip()
    if stderr:
        return stderr
    stdout = str(payload.get("stdout") or "").strip()
    if stdout:
        return f"No result produced. stdout: {stdout[:500]}"
    return "No result produced"


def _profile_stdout(raw: str) -> str:
    payload = parse_execute_python_result(raw)
    if not payload:
        return raw
    if payload.get("exit_code") == 0:
        return str(payload.get("stdout") or "")
    return str(payload.get("stderr") or payload.get("stdout") or "")


def _codegen_prompt(
    question: str,
    context_text: str,
    *,
    schema_mode: str,
    previous_code: str | None = None,
    previous_error: str | None = None,
) -> list:
    system = get_codegen_rules(schema_mode)
    user = "Grounded schema context:\n\n" + context_text
    user += f"\n\nCâu hỏi: {question}"
    if previous_error:
        user += (
            "\n\nCode trước bị lỗi. Hãy viết lại toàn bộ code đúng.\n"
            f"Code lỗi:\n{previous_code or ''}\n\n"
            f"Lỗi:\n{previous_error}"
        )
    return [SystemMessage(content=system), HumanMessage(content=user)]


async def _generate_code(
    question: str,
    context_text: str,
    *,
    schema_mode: str,
    previous_code: str | None = None,
    previous_error: str | None = None,
) -> str:
    model = get_catalog_llm()
    response = await model.ainvoke(
        _codegen_prompt(
            question,
            context_text,
            schema_mode=schema_mode,
            previous_code=previous_code,
            previous_error=previous_error,
        )
    )
    return _extract_python_code(_message_text(response.content))


async def quick_solve_question(
    session_id: str,
    question: str,
    tables: list[RetrievedTable],
    profile_cache: dict[str, str],
    *,
    schema_mode: str,
    max_retries: int = 1,
) -> dict[str, Any]:
    profiled_files: list[tuple[str, dict | None]] = []
    profile_errors: list[str] = []
    for table in tables:
        raw_profile = await profile_file_core(
            session_id,
            table.csv_path,
            profile_cache,
            schema_mode=schema_mode,
        )
        profile = parse_profile_payload(raw_profile)
        if profile is None:
            profile_errors.append(f"profile_failed: {table.csv_path}: {_profile_stdout(raw_profile)[:300]}")
        profiled_files.append((table.csv_path, profile))

    solve_context = build_solve_context(
        question,
        profiled_files,
        schema_mode=schema_mode,
    )
    context_text = format_solve_context(solve_context)
    allowed_paths = list(solve_context.get("allowed_csv_paths") or [])

    code = await _generate_code(question, context_text, schema_mode=schema_mode)
    error: str | None = None
    payload: dict | None = None
    result: Any = None

    for attempt in range(max_retries + 1):
        validation = validate_generated_code(code, allowed_paths)
        if validation.ok:
            raw = await execute_python_code(session_id, code)
            payload = parse_execute_python_result(raw)
            guarded = guard_result(payload)
            result = guarded.result
            error = guarded.error
        else:
            payload = None
            result = None
            error = validation.error

        if error is None and result is not None:
            error = None
            break

        if error is None:
            error = _execution_error(payload)
        if attempt >= max_retries:
            break
        code = await _generate_code(
            question,
            context_text,
            schema_mode=schema_mode,
            previous_code=code,
            previous_error=error,
        )

    return {
        "result": result,
        "code": code,
        "error": error,
        "payload": payload,
        "context": summarize_solve_context(solve_context),
        "profile_errors": profile_errors,
    }
