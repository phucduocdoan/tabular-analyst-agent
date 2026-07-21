from __future__ import annotations

import shutil
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, FilesystemBackend
from langchain.chat_models import init_chat_model
from langchain_core.tools import tool

from config import settings
from tools.sandbox import execute_python_code, session_dir

_PROFILER_SRC = Path(__file__).parent.parent / "tools" / "profiler.py"

_SKILLS_DIR = Path(__file__).parent.parent.parent / "skills"

SYSTEM_PROMPT = """Bạn là data analyst xử lý CSV/XLSX. Trả lời ngắn gọn bằng tiếng Việt.

Workflow BẮT BUỘC cho mọi câu hỏi về file:
1. Gọi ls / để tìm file (nếu chưa biết tên)
2. Gọi profile_file("tên_file.csv") — BẮT BUỘC trước khi dùng execute_python đọc file đó
3. Dùng header_row từ profile: pd.read_csv("file.csv", header=N, skiprows=range(N) if N>0 else None)
4. Dùng subtotal_rows từ profile để loại dòng tổng nếu cần
5. Trả lời cụ thể

Quy tắc:
- KHÔNG hỏi user tên file
- KHÔNG bỏ qua bước profile_file — file có thể có header lệch hoặc dòng tổng giả
- Trong execute_python dùng đường dẫn TƯƠNG ĐỐI: pd.read_csv("tên_file.csv")
- Luôn print() kết quả — chỉ stdout được trả về
- Trả lời CỤ THỂ: liệt kê tên, số, giá trị tìm được
"""


def build_agent(session_id: str, checkpointer):
    workspace = session_dir(session_id)
    shutil.copy(_PROFILER_SRC, workspace / "_profiler.py")
    _profile_cache: dict[str, str] = {}

    @tool
    async def execute_python(code: str) -> str:
        """Execute Python for CSV/XLSX analysis in the current session workspace.

        Available input files are under /workspace. Print compact JSON or text.
        In local mode this uses the current Python environment and is not security-isolated.
        In docker mode the container has no network.
        """
        return await execute_python_code(session_id, code)

    @tool
    async def profile_file(filename: str) -> str:
        """Profile structure of a CSV/XLSX file. Call this FIRST before any analysis.
        Returns JSON with: detected format (normal/eav/multi-table), header_row index,
        column names/types/null%/ranges/examples, subtotal_rows to exclude, and search_hint.
        Results are cached per filename.
        """
        if filename in _profile_cache:
            return _profile_cache[filename]

        safe = filename.replace("\\", "\\\\").replace("'", "\\'")
        code = f"from _profiler import WorkbookProfiler; print(WorkbookProfiler().profile('{safe}'))"
        result = await execute_python_code(session_id, code)
        _profile_cache[filename] = result
        return result

    model = init_chat_model(
        model=settings.gemini_model,
        model_provider="google_genai",
        include_thoughts=True,
        google_api_key=settings.google_api_key,
    )

    backend = CompositeBackend(
        default=FilesystemBackend(root_dir=workspace, virtual_mode=True),
        routes={"/skills/": FilesystemBackend(root_dir=str(_SKILLS_DIR), virtual_mode=True)},
    )
    return create_deep_agent(
        model=model,
        tools=[execute_python, profile_file],
        system_prompt=SYSTEM_PROMPT,
        backend=backend,
        checkpointer=checkpointer,
        skills=["/skills/"],
    )



async def stream_agent(agent, session_id: str, message: str) -> AsyncIterator[dict[str, Any]]:
    config = {"configurable": {"thread_id": session_id}, "recursion_limit": 50}
    inputs = {"messages": [{"role": "user", "content": message}]}

    async for event in agent.astream_events(inputs, config=config, version="v2"):
        kind = event["event"]

        if kind == "on_chat_model_stream":
            chunk = event["data"]["chunk"]
            content = chunk.content
            if isinstance(content, list):
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "text" and block.get("text"):
                        yield {"event": "token", "text": block["text"]}
                    elif block.get("type") == "thinking" and block.get("thinking"):
                        yield {"event": "thinking", "text": block["thinking"]}
            elif isinstance(content, str) and content:
                yield {"event": "token", "text": content}
            for call in (chunk.tool_call_chunks or []):
                if call.get("name") or call.get("args"):
                    yield {
                        "event": "tool_call_delta",
                        "name": call.get("name"),
                        "args": call.get("args"),
                        "id": call.get("id"),
                    }

        elif kind == "on_tool_start":
            yield {
                "event": "tool_start",
                "name": event.get("name"),
                "id": event.get("run_id"),
                "input": event["data"].get("input"),
            }

        elif kind == "on_tool_end":
            output = event["data"].get("output")
            yield {
                "event": "tool_result",
                "name": event.get("name"),
                "id": event.get("run_id"),
                "content": str(output) if output is not None else "",
            }

        elif kind == "on_custom_event" and event.get("name") == "token":
            yield {"event": "token", "text": event.get("data", {}).get("text", "")}

    yield {"event": "done"}
