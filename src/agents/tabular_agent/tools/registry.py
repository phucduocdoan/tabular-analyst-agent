from __future__ import annotations

import json

from langchain_core.tools import tool

from agents.tabular_agent.tools.execute_guard import (
    profile_required_error,
    validate_profiled_table_reads,
)
from agents.tabular_agent.tools.profile import profile_file_core
from agents.tabular_agent.tools.quick_solve import quick_solve_question
from agents.tabular_agent.tools.search import search_tables_core
from schemas.retrieval import RetrievedTable
from tools.sandbox import execute_python_code


def make_tools(
    session_id: str,
    profile_cache: dict[str, str],
    retrieve_fn=None,
    schema_mode: str = "general",
) -> list:
    """Create tools bound to a session workspace."""

    @tool
    async def execute_python(code: str) -> str:
        """Execute Python for tabular analysis. Assign final answer to `result` and print it."""
        profile_error = validate_profiled_table_reads(
            code,
            session_id=session_id,
            profile_cache=profile_cache,
            schema_mode=schema_mode,
        )
        if profile_error:
            return profile_required_error(profile_error)
        return await execute_python_code(session_id, code)

    @tool
    async def profile_file(filename: str) -> str:
        """Profile a CSV/XLSX file to get column names, types, and sample values.
        Call BEFORE any analysis. Results are cached per filename."""
        return await profile_file_core(
            session_id,
            filename,
            profile_cache,
            schema_mode=schema_mode,
        )

    @tool
    async def search_tables(query: str) -> str:
        """Search for relevant CSV files matching the query."""
        return await search_tables_core(session_id, query, retrieve_fn=retrieve_fn)

    @tool
    async def quick_solve(question: str, filenames: list[str]) -> str:
        """Solve a tabular question end-to-end from selected CSV filenames."""
        tables = [
            RetrievedTable(
                doc_id=filename.rsplit("/", 1)[-1].rsplit(".", 1)[0],
                csv_path=filename,
                score=1.0,
                report_type="",
            )
            for filename in filenames
        ]
        result = await quick_solve_question(
            session_id,
            question,
            tables,
            profile_cache,
            schema_mode=schema_mode,
        )
        return json.dumps(result, ensure_ascii=False, default=str)

    return [execute_python, profile_file, search_tables, quick_solve]
