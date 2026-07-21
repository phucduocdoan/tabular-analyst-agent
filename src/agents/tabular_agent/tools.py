from __future__ import annotations

from langchain_core.tools import tool

from tools.sandbox import execute_python_code


def make_tools(session_id: str, profile_cache: dict[str, str]) -> list:
    """Create execute_python and profile_file tools bound to a session workspace."""

    @tool
    async def execute_python(code: str) -> str:
        """Execute Python for tabular analysis. Assign float result to `result` and print it."""
        return await execute_python_code(session_id, code)

    @tool
    async def profile_file(filename: str) -> str:
        """Profile a CSV/XLSX file to get column names, types, and sample values.
        Call BEFORE any analysis. Results are cached per filename."""
        if filename in profile_cache:
            return profile_cache[filename]
        safe = filename.replace("\\", "\\\\").replace("'", "\\'")
        code = f"from _profiler import WorkbookProfiler; print(WorkbookProfiler().profile('{safe}'))"
        result = await execute_python_code(session_id, code)
        profile_cache[filename] = result
        return result

    return [execute_python, profile_file]
