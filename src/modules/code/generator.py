"""Code generator: produces pandas code from a question + retrieved CSV tables."""
from __future__ import annotations

import re
from pathlib import Path

from llm.factory import get_chat_model
from modules.code.prompt import BCTC, GENERAL
from schemas.retrieval import RetrievedTable
from tools.profiler import WorkbookProfiler

_FENCE_RE = re.compile(r"```(?:python)?\n?(.*?)```", re.DOTALL)


def _strip_fences(text: str) -> str:
    m = _FENCE_RE.search(text)
    return m.group(1).strip() if m else text.strip()


def _table_context(t: RetrievedTable, data_dir: str, schema_mode: str) -> str:
    path = Path(data_dir) / t.csv_path
    if schema_mode == "general":
        try:
            profile = WorkbookProfiler().profile(str(path))
            return f"# File: {t.csv_path}\nProfile:\n{profile}"
        except Exception:
            pass
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        return f"# File: {t.csv_path}\n" + "\n".join(lines[:36])
    except OSError:
        return f"# File: {t.csv_path}\n(file not found)"


def generate_pandas_query(
    question: str,
    tables: list[RetrievedTable],
    data_dir: str = "mock_data",
    previous_error: str | None = None,
    schema_mode: str = "general",
) -> str:
    context_block = "\n\n".join(_table_context(t, data_dir, schema_mode) for t in tables)
    user_msg = f"Câu hỏi: {question}\n\nDữ liệu CSV:\n{context_block}"
    if previous_error:
        user_msg += f"\n\nCode trước bị lỗi khi chạy:\n{previous_error}\n\nHãy viết lại code khắc phục lỗi này."

    system_prompt = BCTC if schema_mode == "bctc" else GENERAL
    model = get_chat_model(temperature=0)
    response = model.invoke([
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_msg},
    ])
    return _strip_fences(str(response.content))
