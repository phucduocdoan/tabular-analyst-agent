from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable
from pathlib import Path

from langchain_core.callbacks.manager import adispatch_custom_event
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from loguru import logger

from agents.tabular_agent.lang import pick
from agents.tabular_agent.prompt import (
    COMPETITION_QUERY_PLAN_PROMPT,
    NO_FILES_ANSWER,
    NO_FILES_ANSWER_EN,
    ORCHESTRATE_PROMPT,
    VERIFY_COVERAGE_PROMPT,
    get_format_answer_system,
    get_repl_system,
)
from agents.tabular_agent.schemas import (
    OrchestrationOutput,
    QueryPlanOutput,
    VerifyCoverageOutput,
)
from agents.tabular_agent.solve.grounding import (
    build_solve_context,
    format_solve_context,
    parse_profile_payload,
    summarize_solve_context,
)
from agents.tabular_agent.solve.guards import guard_result
from agents.tabular_agent.solve.profile import profile_file_core
from agents.tabular_agent.state import TabularState
from agents.tabular_agent.utils import (
    compact_messages,
    get_last_human_content,
    message_text,
    scrub_paths,
)
from config import settings
from tools.sandbox import execute_python_code


def make_orchestrate_node(model) -> Callable:
    structured = model.with_structured_output(OrchestrationOutput)

    async def orchestrate_node(state: TabularState) -> dict:
        question = get_last_human_content(state["messages"])
        pruned = compact_messages(
            list(state["messages"]),
            max_turns=settings.max_prompt_turns,
        )
        history = pruned[:-1] if pruned and isinstance(pruned[-1], HumanMessage) else pruned
        msgs = [*history, HumanMessage(content=question)]
        try:
            result: OrchestrationOutput = await structured.ainvoke([SystemMessage(content=ORCHESTRATE_PROMPT), *msgs])
        except Exception:
            logger.exception("orchestrate.structured_output_failed question={!r}", question[:120])
            result = OrchestrationOutput()
        existing_reuse = state.get("reuse_files", False)   # pipeline run() pre-staged tables
        action = result.action or "retrieve_new"
        decision = action if action in {"retrieve_new", "reuse_previous", "no_data_needed"} else "no_data_needed"
        reuse_files = existing_reuse or decision == "reuse_previous"
        return {
            "intent": "chitchat" if action == "chitchat" else "analysis",
            "resolved_question": result.resolved_question or question,
            "direct_answer": result.direct_answer,
            "retrieval_decision": decision,
            "rewritten_query": result.rewritten_query or (question if decision == "retrieve_new" else ""),
            "hypothetical_answer": result.hyde,
            "multi_queries": result.multi_queries,
            "reuse_files": reuse_files,
            "debug": {
                "orchestration_action": action,
                "resolved_question": result.resolved_question,
                "retrieval_decision": decision,
                "rewritten_query": result.rewritten_query,
                "multi_queries": result.multi_queries,
                "has_hyde": bool(result.hyde),
                "orchestration_reason": result.reason,
                "reuse_files": reuse_files,
            },
        }
    return orchestrate_node


def make_query_plan_node(model) -> Callable:
    structured = model.with_structured_output(QueryPlanOutput)

    async def query_plan_node(state: TabularState) -> dict:
        question = get_last_human_content(state["messages"])
        try:
            result: QueryPlanOutput = await structured.ainvoke([
                SystemMessage(content=COMPETITION_QUERY_PLAN_PROMPT),
                HumanMessage(content=question),
            ])
        except Exception:
            result = QueryPlanOutput()
        return {
            "intent": "analysis",
            "resolved_question": result.resolved_question or question,
            "retrieval_decision": "retrieve_new",
            "rewritten_query": result.rewritten_query or question,
            "hypothetical_answer": result.hyde,
            "multi_queries": result.multi_queries,
            "reuse_files": state.get("reuse_files", False),
            "debug": {
                "resolved_question": result.resolved_question,
                "retrieval_decision": "retrieve_new",
                "rewritten_query": result.rewritten_query,
                "multi_queries": result.multi_queries,
                "has_hyde": bool(result.hyde),
                "query_plan_reason": result.reason,
            },
        }
    return query_plan_node


def make_direct_answer_node() -> Callable:
    def direct_answer_node(state: TabularState) -> dict:
        answer = (state.get("direct_answer") or "").strip()
        if not answer:
            answer = pick(
                get_last_human_content(state["messages"]),
                "Mình có thể hỗ trợ phân tích dữ liệu bảng khi bạn đặt câu hỏi về file.",
                "I can help analyze tabular data once you ask a question about a file.",
            )
        return {"messages": [AIMessage(content=answer)]}
    return direct_answer_node


def make_retrieval_node(retrieve_fn, list_files_fn=None) -> Callable:
    async def retrieval_node(state: TabularState) -> dict:
        if state.get("reuse_files") and state.get("retrieved_files"):
            return {}
        queries: list[str] = []
        if q := state.get("rewritten_query"):
            queries.append(q)
        queries.extend(state.get("multi_queries") or [])
        hyde_text = state.get("hypothetical_answer")
        results = await retrieve_fn(queries, hyde_text, settings.retrieval_top_k) if queries else []
        fallback_used = False
        if not results and list_files_fn is not None:
            results = list_files_fn() or []
            fallback_used = bool(results)
        return {
            "retrieved_files": results,
            "debug": {"retrieval_fallback": fallback_used} if fallback_used else {},
        }
    return retrieval_node


def make_verify_coverage_node(model) -> Callable:
    structured = model.with_structured_output(VerifyCoverageOutput)

    async def _node(state: TabularState) -> dict:
        retrieved = state.get("retrieved_files") or []
        if not retrieved:
            return {"debug": {"retrieval_count": 0}}

        question = state.get("resolved_question") or get_last_human_content(state["messages"])

        lines = []
        for i, f in enumerate(retrieved, 1):
            kws = ", ".join(f.keywords) if f.keywords else "-"
            desc = f.description or "-"
            lines.append(
                f"{i}. doc_id={f.doc_id}\n"
                f"   csv_path={f.csv_path}\n"
                f"   report_type={f.report_type or '-'}\n"
                f"   description={desc}\n"
                f"   keywords=[{kws}]"
            )

        prompt = VERIFY_COVERAGE_PROMPT.format(
            question=question,
            files_list="\n".join(lines),
        )
        try:
            result: VerifyCoverageOutput = await structured.ainvoke([
                SystemMessage(content="Bạn chọn các file liên quan để trả lời câu hỏi dữ liệu."),
                HumanMessage(content=prompt),
            ])
            relevant = set(result.relevant)
        except Exception:
            logger.exception("verify_coverage.structured_output_failed question={!r} n_files={}",
                             question[:120], len(retrieved))
            relevant = {f.doc_id for f in retrieved}

        verify_fallback_keep_all = not relevant
        filtered = [f for f in retrieved if f.doc_id in relevant] if relevant else retrieved

        return {
            "retrieved_files": filtered,
            "debug": {
                "retrieval_count": len(retrieved),
                "verify_question": question,
                "verify_prompt_files": lines,
                "verify_model_relevant": sorted(relevant),
                "verify_kept": len(filtered),
                "verify_dropped": len(retrieved) - len(filtered),
                "verify_fallback_keep_all": verify_fallback_keep_all,
            },
        }
    return _node


def route_after_verify_coverage(state: TabularState) -> str:
    return "solve" if (state.get("retrieved_files") or []) else "no_files"


def make_no_files_node() -> Callable:
    def no_files_node(state: TabularState) -> dict:
        answer = pick(get_last_human_content(state["messages"]), NO_FILES_ANSWER, NO_FILES_ANSWER_EN)
        return {"messages": [AIMessage(content=answer)]}
    return no_files_node


_RUN_CODE_TOOL = {
    "name": "run_code",
    "description": "Execute a Python snippet in the persistent sandbox. Returns stdout and result.",
    "parameters": {
        "type": "object",
        "properties": {"code": {"type": "string", "description": "Python code to run"}},
        "required": ["code"],
    },
}


_TRACE_CODE_CHARS = 4000
_TRACE_OUTPUT_CHARS = 3000


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + f"\n[... truncated {len(text) - limit} chars]"


_RESULT_LABEL = re.compile(r".{0,30}?\b(?:result|ket\s*qua)[^\W\d]*(?:\s+(?:is|la))?(?:\s*(?:[:=]|->|-\s)\s*|\s+)", re.IGNORECASE)


def _is_result_label(prefix: str) -> bool:
    """A short label ending right where the value starts: "RESULT:", "result =", "Final result -", "Kết quả:"."""
    plain = "".join(c for c in unicodedata.normalize("NFD", prefix.replace("đ", "d").replace("Đ", "D")) if not unicodedata.combining(c))
    return len(prefix) <= 30 and _RESULT_LABEL.fullmatch(plain) is not None


def _printed_result(payload: dict, stdout: str) -> bool:
    """True when the code already printed its result: a line equal to TEXT (only as the last non-blank lines of stdout)
    or to a short result label + TEXT.

    TEXT is str or repr of the original result; a multi-line TEXT must continue contiguously on the following lines.
    """
    if not payload.get("has_result"):
        return False
    shown = [line.strip() for line in stdout.splitlines()]
    for text in (payload.get("result_str"), payload.get("result_repr"), repr(payload.get("result"))):
        if text is None or len(text) > settings.max_execute_python_stdout_chars:
            continue
        want = [line.strip() for line in scrub_paths(text).splitlines()]
        if not want or not want[0]:
            continue
        for i in range(len(shown) - len(want) + 1):
            if shown[i + 1:i + len(want)] != want[1:] or not shown[i].endswith(want[0]):
                continue
            prefix = shown[i][:len(shown[i]) - len(want[0])]
            if prefix:
                if _is_result_label(prefix):
                    return True
            elif not any(shown[i + len(want):]):
                return True
    return False


async def _emit_step(phase: str, step_id: str, title: str, content: str = "", status: str = "ok") -> None:
    """Send a UI trace event (step_start / step_result) alongside the graph stream.

    Outside a streamed graph run (unit tests, pipeline run()) there is no parent run to
    attach to; the trace is optional, so that case is ignored.
    """
    try:
        await adispatch_custom_event(
            phase, {"id": step_id, "title": title, "content": content, "status": status}
        )
    except RuntimeError:
        pass


def make_solve_node(model, profile_cache: dict, schema_mode: str) -> Callable:
    """Profile files, run REPL loop, validate result — all inline, no sub-graph."""
    async def solve_node(state: TabularState) -> dict:
        session_id = _session_id_from_state(state)
        tables = state.get("retrieved_files") or []
        user_text = get_last_human_content(state["messages"])

        if tables:
            names = ", ".join(Path(t.csv_path).name for t in tables)
            title = f"Selected file{'s' if len(tables) > 1 else ''}: {names}"
            await _emit_step("step_start", "file", title)
            await _emit_step("step_result", "file", title, "\n".join(t.csv_path for t in tables))

        # 1. Profile + ground
        profiled: list[tuple[str, dict | None]] = []
        errors: list[str] = []
        for table in tables:
            csv_path = table.csv_path
            raw = await profile_file_core(session_id, csv_path, profile_cache, schema_mode=schema_mode)
            profile = parse_profile_payload(raw)
            if profile is None:
                errors.append(f"profile_failed:{csv_path}")
            profiled.append((csv_path, profile))

        if not any(p is not None for _, p in profiled):
            err = (errors or ["unknown"])[0]
            logger.warning("solve.all_profiles_failed session={} errors={}", session_id, errors)
            return {
                "messages": [AIMessage(content=pick(
                    user_text,
                    f"Mình chưa đọc được dữ liệu. Lỗi: {err}",
                    f"I couldn't read the data. Error: {err}",
                ))],
                "last_error": f"all_profiles_failed: {err}",
                "last_result": None,
                "debug": {"profile_errors": errors},
            }

        question = state.get("resolved_question") or get_last_human_content(state["messages"])
        solve_ctx = build_solve_context(question, profiled, schema_mode=schema_mode)
        context_text = format_solve_context(solve_ctx)
        allowed_paths = list(solve_ctx.get("allowed_csv_paths") or [])

        # 2. REPL loop — messages are local vars, never stored in state
        system_text = get_repl_system(schema_mode=schema_mode, context_text=context_text)
        tool_choice = "any" if settings.llm_backend == "gemini" else "required"
        bound = model.bind_tools([_RUN_CODE_TOOL], tool_choice=tool_choice)
        repl_msgs: list = [
            SystemMessage(content=system_text),
            HumanMessage(content=question),
        ]

        last_payload: dict | None = None
        last_code = ""
        repl_steps = 0
        prev_failed = False

        for _ in range(settings.repl_max_steps):
            response = await bound.ainvoke(repl_msgs)
            repl_msgs.append(response)
            tool_calls = getattr(response, "tool_calls", []) or []
            if not tool_calls:
                break
            for tc in tool_calls:
                code = tc["args"].get("code", "")
                step_id = f"step-{repl_steps + 1}"
                title = f"Step {repl_steps + 1}: pandas code" + (" (fix after error)" if prev_failed else "")
                await _emit_step("step_start", step_id, title, _clip(code, _TRACE_CODE_CHARS))
                try:
                    payload = json.loads(await execute_python_code(session_id, code))
                except Exception as exc:
                    await _emit_step("step_result", step_id, title, _clip(scrub_paths(f"{type(exc).__name__}: {exc}"), _TRACE_OUTPUT_CHARS), "error")
                    raise
                repl_steps += 1
                if payload.get("has_result"):
                    last_payload = payload
                    last_code = code
                stdout = scrub_paths((payload.get("stdout") or "")[:settings.max_execute_python_stdout_chars])
                stderr_raw = scrub_paths(payload.get("stderr") or "")
                stderr = stderr_raw if len(stderr_raw) <= 2000 else "[...truncated head...]\n" + stderr_raw[-2000:]
                result_line = scrub_paths(_clip(f"\nresult = {payload['result']!r}", settings.max_execute_python_stdout_chars)) if payload.get("has_result") else ""
                err_line = f"\n[stderr] {stderr}" if stderr else ""
                # The step shown to the user skips result_line when the code already printed that exact line.
                shown_result = "" if _printed_result(payload, stdout) else result_line
                prev_failed = payload.get("exit_code", 0) != 0
                await _emit_step(
                    "step_result", step_id, title,
                    _clip((stdout + shown_result + err_line).strip() or "(no output)", _TRACE_OUTPUT_CHARS),
                    "error" if prev_failed else "ok",
                )
                logger.info(
                    "repl.step session={} step={} has_result={} stderr={!r} code={!r}",
                    session_id, repl_steps,
                    bool(payload.get("has_result")),
                    (payload.get("stderr") or "")[:200],
                    code[:200],
                )
                repl_msgs.append(ToolMessage(
                    content=stdout + result_line + err_line, tool_call_id=tc["id"]
                ))
            if last_payload is not None:
                break

        if last_payload is None:
            logger.warning("solve.no_result_after_all_steps session={} steps={}", session_id, repl_steps)
            return {
                "messages": [AIMessage(content=pick(
                    user_text,
                    "Mình đã thử phân tích nhưng chưa lấy được kết quả. Vui lòng thử lại.",
                    "I tried to analyze the data but could not get a result. Please try again.",
                ))],
                "last_error": "repl_loop: no result after all steps",
                "last_result": None,
                "last_code": last_code,
                "last_repl_steps": repl_steps,
                "debug": {"solve_context": summarize_solve_context(solve_ctx), "profile_errors": errors},
            }

        # 3. Validate
        guarded = guard_result(last_payload)
        if guarded.ok:
            return {
                "last_result": guarded.result,
                "last_code": last_code,
                "last_evidence": guarded.evidence,
                "last_error": None,
                "last_source_files": allowed_paths,
                "last_repl_steps": repl_steps,
                "debug": {"solve_context": summarize_solve_context(solve_ctx), "profile_errors": errors},
            }
        logger.warning("solve.guard_failed session={} error={}", session_id, guarded.error)
        return {
            "messages": [AIMessage(content=pick(
                user_text,
                f"Lỗi xác thực kết quả: {guarded.error}",
                f"Result validation failed: {guarded.error}",
            ))],
            "last_error": guarded.error,
            "last_result": None,
            "last_code": last_code,
            "last_repl_steps": repl_steps,
            "debug": {"profile_errors": errors},
        }

    return solve_node


def make_format_answer_node(model, schema_mode: str) -> Callable:
    async def format_answer_node(state: TabularState) -> dict:
        if state.get("last_error") or state.get("last_result") is None:
            return {}

        question = state.get("resolved_question") or get_last_human_content(state["messages"])
        result = state.get("last_result")
        evidence = state.get("last_evidence") or ""
        sources = state.get("last_source_files") or []
        prompt = (
            f"Câu hỏi: {question}\n\n"
            f"Kết quả đã tính: {scrub_paths(_clip(repr(result), settings.max_execute_python_stdout_chars))}\n\n"
            f"Bằng chứng stdout:\n{evidence}\n\n"
            f"Nguồn: {', '.join(sources) if sources else 'không rõ'}"
        )

        try:
            response = await model.ainvoke([
                SystemMessage(content=get_format_answer_system(schema_mode)),
                HumanMessage(content=prompt),
            ])
            content = message_text(response.content).strip()
        except Exception:
            content = ""

        return {"messages": [AIMessage(content=content or scrub_paths(_clip(str(result), settings.max_execute_python_stdout_chars)))]}

    return format_answer_node


def _session_id_from_state(state: TabularState) -> str:
    return state.get("session_id") or ""  # type: ignore[return-value]
