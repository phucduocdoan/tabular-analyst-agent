"""F-A1 · Pipeline Agent.

Agent-based path for complex multi-table BCTC queries.
Uses deepagents + DuckDB skill, stateless (checkpointer=None).
"""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, FilesystemBackend
from langchain.chat_models import init_chat_model
from langchain_core.tools import tool

from config import settings
from modules.types import RetrievedTable
from tools.sandbox import execute_python_code, session_dir

_SKILLS_DIR = Path(__file__).parent.parent.parent / "skills"
_PROFILER_SRC = Path(__file__).parent.parent / "tools" / "profiler.py"

_SYSTEM_PROMPT_BCTC = """Bạn phân tích CSV Báo cáo tài chính Việt Nam (BCTC).

Mỗi file CSV có 5 cột cố định: chi_tieu, ma_so (float64), thuyet_minh, nam_nay, nam_truoc.

Workflow BẮT BUỘC cho mỗi câu hỏi:
1. Gọi profile_file("data/FILENAME.csv") để xem tên chi_tieu thực tế và ma_so tương ứng
2. Dùng ma_so từ profile để filter chính xác: df[df['ma_so'] == 10.0] — KHÔNG đoán tên chi_tieu
3. Dùng DuckDB (skill /skills/data-analysis/SKILL.md) khi cần join nhiều file
4. LUÔN kết thúc code bằng: result = <số float>; print(result)
5. KHÔNG dùng print() với biến khác tên 'result'
6. Kết quả tỉ lệ/hệ số (ROE, ROA, D/E...) là số thập phân, KHÔNG nhân 100 thành %
"""

_SYSTEM_PROMPT_GENERAL = """Bạn phân tích file CSV và trả lời câu hỏi bằng code Python.

Workflow BẮT BUỘC cho mỗi câu hỏi:
1. Gọi profile_file("data/FILENAME.csv") để khám phá cấu trúc thực tế — tên cột, kiểu dữ liệu, giá trị ví dụ
2. Dùng tên cột từ profile để viết code chính xác — KHÔNG đoán tên cột hay kiểu dữ liệu
3. Dùng DuckDB (skill /skills/data-analysis/SKILL.md) khi cần join nhiều file
4. LUÔN kết thúc code bằng: result = <số float>; print(result)
5. KHÔNG dùng print() với biến khác tên 'result'
6. Kết quả tỉ lệ/hệ số là số thập phân, KHÔNG nhân 100 thành %
"""


async def run_analysis_agent(
    question: str,
    tables: list[RetrievedTable],
    data_dir: str = "mock_data",
    schema_mode: str = "general",
) -> tuple[float | None, str | None]:
    """Run a deepagents agent for one question. Returns (result_float, last_code)."""
    session_id = f"pipeline_{uuid.uuid4().hex[:12]}"
    workspace = session_dir(session_id)

    # Copy CSV files to workspace/data/ so agent can read them via relative path
    data_subdir = workspace / "data"
    data_subdir.mkdir(exist_ok=True)
    for t in tables:
        src = Path(data_dir) / t.csv_path  # e.g. mock_data/data/VNM_kqkd_2024.csv
        dst = workspace / t.csv_path        # workspaces/pipeline_xxx/data/VNM_kqkd_2024.csv
        if src.exists():
            shutil.copy(src, dst)
    shutil.copy(_PROFILER_SRC, workspace / "_profiler.py")
    _profile_cache: dict[str, str] = {}

    @tool
    async def execute_python(code: str) -> str:
        """Execute Python for BCTC analysis. print() your numeric result as a plain float."""
        return await execute_python_code(session_id, code)

    @tool
    async def profile_file(filename: str) -> str:
        """Profile a CSV file to see actual chi_tieu names and ma_so codes. Call BEFORE analysis."""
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
        google_api_key=settings.google_api_key,
    )
    backend = CompositeBackend(
        default=FilesystemBackend(root_dir=workspace, virtual_mode=True),
        routes={"/skills/": FilesystemBackend(root_dir=str(_SKILLS_DIR), virtual_mode=True)},
    )
    system_prompt = _SYSTEM_PROMPT_BCTC if schema_mode == "bctc" else _SYSTEM_PROMPT_GENERAL
    agent = create_deep_agent(
        model=model,
        tools=[execute_python, profile_file],
        system_prompt=system_prompt,
        backend=backend,
        checkpointer=None,
        skills=["/skills/"],
    )

    file_list = "\n".join(f"- {t.csv_path}" for t in tables)
    message = f"Files CSV có sẵn:\n{file_list}\n\nCâu hỏi: {question}"

    config = {"configurable": {}, "recursion_limit": 100}
    inputs = {"messages": [{"role": "user", "content": message}]}

    last_result: float | None = None
    last_code: str | None = None
    pending_code: str | None = None

    try:
        async for event in agent.astream_events(inputs, config=config, version="v2"):
            if event["event"] == "on_tool_start" and event.get("name") == "execute_python":
                inp = event["data"].get("input") or {}
                pending_code = inp.get("code") if isinstance(inp, dict) else None

            elif event["event"] == "on_tool_end" and event.get("name") == "execute_python":
                raw = event["data"].get("output") or ""
                output = raw.content if hasattr(raw, "content") else str(raw)
                try:
                    payload = json.loads(output)
                    stdout = payload.get("stdout", "").strip()
                    last_result = float(stdout)
                    last_code = pending_code  # only store code that produced valid float
                except (ValueError, KeyError, json.JSONDecodeError):
                    pass
    finally:
        shutil.rmtree(workspace, ignore_errors=True)

    return last_result, last_code
