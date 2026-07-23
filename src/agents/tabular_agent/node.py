from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.prebuilt import ToolNode

from agents.tabular_agent.helpers import (
    compact_messages,
    get_last_human_content,
    parse_execute_python_result,
)
from agents.tabular_agent.prompt import (
    CHITCHAT_SYSTEM_PROMPT,
    HYDE_PROMPT,
    INTENT_PROMPT,
    MULTI_QUERY_PROMPT,
    REWRITE_PROMPT,
    SELF_CORRECT_PROMPT,
)
from agents.tabular_agent.state import TabularState
from agents.tabular_agent.tools.profile import format_profile_summaries
from config import settings


def make_intent_node(model) -> Callable:
    """Classify user intent into: analysis | chitchat | clarification."""
    def intent_node(state: TabularState) -> dict:
        question = get_last_human_content(state["messages"])
        response = model.invoke([
            SystemMessage(content=INTENT_PROMPT),
            HumanMessage(content=question),
        ])
        intent = response.content.strip().lower()
        if intent not in ("analysis", "chitchat", "clarification"):
            intent = "analysis"
        return {"intent": intent, "debug": {"intent": intent}}
    return intent_node


def make_rewrite_node(model) -> Callable:
    """Rewrite + HyDE + Multi-Query in parallel for richer retrieval signal."""
    async def rewrite_node(state: TabularState) -> dict:
        question = get_last_human_content(state["messages"])
        rewrite_resp, hyde_resp, multi_resp = await asyncio.gather(
            model.ainvoke([HumanMessage(content=REWRITE_PROMPT.format(question=question))]),
            model.ainvoke([HumanMessage(content=HYDE_PROMPT.format(question=question))]),
            model.ainvoke([HumanMessage(content=MULTI_QUERY_PROMPT.format(question=question))]),
        )
        rewritten = rewrite_resp.content.strip()
        hypothetical = hyde_resp.content.strip()
        try:
            variants = json.loads(multi_resp.content.strip())
            variants = variants if isinstance(variants, list) else []
        except (json.JSONDecodeError, ValueError):
            variants = []
        return {
            "rewritten_query": rewritten,
            "hypothetical_answer": hypothetical,
            "multi_queries": variants,
            "debug": {"rewritten_query": rewritten, "multi_queries": variants, "hyde": hypothetical[:80]},
        }
    return rewrite_node


def make_retrieval_node(retrieve_fn) -> Callable:
    """Run multi-query retrieval using state fields, write results to retrieved_files."""
    async def retrieval_node(state: TabularState) -> dict:
        if state.get("retrieved_files"):
            return {}

        queries: list[str] = []
        if q := state.get("rewritten_query"):
            queries.append(q)
        queries.extend(state.get("multi_queries") or [])
        if not queries:
            return {}
        hyde_text = state.get("hypothetical_answer")
        results = await retrieve_fn(queries, hyde_text, 5)
        return {"retrieved_files": results}
    return retrieval_node


def _numeric_value(value) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    try:
        return float(text)
    except ValueError:
        pass
    matches = re.findall(r"[-+]?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?", text)
    if not matches:
        return None
    try:
        return float(matches[-1].replace(",", ""))
    except ValueError:
        return None


def _parse_json_dict(content: str) -> dict | None:
    try:
        payload = json.loads(content or "")
    except (TypeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _parse_search_results(content: str) -> list[dict] | None:
    try:
        payload = json.loads(content or "")
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, list):
        return None

    results: list[dict] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        csv_path = item.get("csv_path")
        if not csv_path:
            continue
        doc_id = item.get("doc_id") or str(csv_path).rsplit("/", 1)[-1].rsplit(".", 1)[0]
        results.append({
            "doc_id": doc_id,
            "csv_path": str(csv_path),
            "score": item.get("score", 0),
            "report_type": item.get("report_type", ""),
        })
    return results


def make_agent_node(
    model,
    model_with_tools,
    system_prompt: str,
    profile_cache: dict[str, str] | None = None,
) -> Callable:
    """ReAct agent node. Uses plain model for chitchat, tool-bound model for analysis."""
    def agent_node(state: TabularState) -> dict:
        intent = state.get("intent", "analysis")
        prompt_messages = compact_messages(
            list(state["messages"]),
            max_turns=settings.max_prompt_turns,
            max_tool_chars=settings.max_tool_message_chars,
            max_stdout_chars=settings.max_execute_python_stdout_chars,
        )

        if intent in ("chitchat", "clarification"):
            messages = [SystemMessage(content=CHITCHAT_SYSTEM_PROMPT)] + prompt_messages
            response = model.invoke(messages)
            return {"messages": [response]}

        system = system_prompt
        rewritten = state.get("rewritten_query")

        if rewritten:
            system += f"\n\nQuery tối ưu cho tìm kiếm: {rewritten}"
        profile_filenames: set[str] | None = None
        if retrieved := state.get("retrieved_files"):
            hints = "\n".join(f"- {r['csv_path']} (score: {r.get('score', '')})" for r in retrieved)
            system += f"\n\nFiles phù hợp với câu hỏi:\n{hints}"
            profile_filenames = {
                str(r.get("csv_path"))
                for r in retrieved
                if isinstance(r, dict) and r.get("csv_path")
            }
        if profile_cache:
            profile_block = format_profile_summaries(profile_cache, profile_filenames)
            if profile_block:
                system += "\n\n" + profile_block

        messages = [SystemMessage(content=system)] + prompt_messages
        response = model_with_tools.invoke(messages)
        return {"messages": [response]}
    return agent_node


def make_tools_node(tool_node: ToolNode) -> Callable:
    """Execute tools, track attempt count, last_code, and last_error."""
    async def tools_node(state: TabularState) -> dict:
        result = await tool_node.ainvoke(state)

        last_msg = state["messages"][-1]
        tool_calls = getattr(last_msg, "tool_calls", None) or []
        py_calls = [tc for tc in tool_calls if tc["name"] == "execute_python"]
        solve_calls = [tc for tc in tool_calls if tc["name"] == "quick_solve"]

        last_code: str | None = py_calls[-1]["args"].get("code") if py_calls else None
        last_result: object = None
        retrieved_files: list[dict] | None = None

        last_error: str | None = None
        for msg in result.get("messages", []):
            tool_name = getattr(msg, "name", "") or ""
            content = getattr(msg, "content", "") or ""

            if tool_name == "execute_python":
                payload = parse_execute_python_result(content)
                if not payload:
                    last_error = "Unparseable execute_python payload"
                    continue
                if payload.get("exit_code", 0) != 0:
                    last_error = (payload.get("stderr") or payload.get("stdout") or "")[:500]
                    continue
                value = payload.get("result") if payload.get("has_result") else payload.get("stdout")
                parsed = _numeric_value(value)
                if parsed is not None:
                    last_result = parsed

            elif tool_name == "quick_solve":
                payload = _parse_json_dict(content)
                if not payload:
                    last_error = "Unparseable quick_solve payload"
                    continue
                if payload.get("result") is not None:
                    last_result = payload["result"]
                if payload.get("code"):
                    last_code = str(payload["code"])
                if payload.get("error"):
                    last_error = str(payload["error"])[:500]

            elif tool_name == "search_tables":
                parsed_results = _parse_search_results(content)
                if parsed_results is None:
                    last_error = "Unparseable search_tables payload"
                    continue
                retrieved_files = parsed_results

        code_calls = py_calls + solve_calls
        updates: dict = {
            **result,
            "attempt": state.get("attempt", 0) + len(code_calls),
            "last_error": last_error,
        }
        if last_code:
            updates["last_code"] = last_code
        if last_result is not None:
            updates["last_result"] = last_result
        if retrieved_files is not None:
            updates["retrieved_files"] = retrieved_files
        return updates
    return tools_node


def make_self_correct_node(model) -> Callable:
    """Inject a focused error-analysis prompt so agent_node can rewrite the code."""
    def self_correct_node(state: TabularState) -> dict:
        error = state.get("last_error") or ""
        code = state.get("last_code") or "(code không có)"
        prompt = SELF_CORRECT_PROMPT.format(code=code, error=error)
        return {
            "messages": [HumanMessage(content=prompt)],
            "last_error": None,
        }
    return self_correct_node


def make_force_tool_node() -> Callable:
    """Nudge analysis turns back to tools once when the model tries to answer without execution."""
    def force_tool_node(state: TabularState) -> dict:
        retrieved = state.get("retrieved_files") or []
        filenames = [str(r.get("csv_path")) for r in retrieved if isinstance(r, dict) and r.get("csv_path")]
        file_hint = f"\nFiles nên dùng: {filenames}" if filenames else ""
        return {
            "messages": [HumanMessage(content=(
                "Bạn chưa gọi tool để tính toán. Với câu hỏi analysis, hãy gọi quick_solve "
                "với question gốc và danh sách filenames liên quan; hoặc gọi profile_file rồi execute_python. "
                "Không trả lời bằng suy luận từ profile nếu chưa chạy tool."
                f"{file_hint}"
            ))],
            "tool_guard_count": state.get("tool_guard_count", 0) + 1,
        }
    return force_tool_node
