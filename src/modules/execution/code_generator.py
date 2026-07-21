"""F-21 · Code Generator.

Generates a pandas code string from a question + retrieved CSV tables.
schema_mode="bctc"    — hardcoded 5-column BCTC schema in prompt + raw CSV preview
schema_mode="general" — WorkbookProfiler output per file, no hardcoded schema (default)
"""
from __future__ import annotations

import re
from pathlib import Path

from langchain.chat_models import init_chat_model

from config import settings
from modules.types import RetrievedTable
from tools.profiler import WorkbookProfiler

_SYSTEM_PROMPT_BCTC = """Bạn sinh Python/pandas code để trả lời câu hỏi tài chính từ CSV BCTC Việt Nam.

CSV có 5 cột cố định: chi_tieu, ma_so, thuyet_minh, nam_nay, nam_truoc
- chi_tieu: tên chỉ tiêu (str, dùng để filter)
- ma_so: mã số dòng (float64, ví dụ 100.0, 300.0, 400.0) — KHÔNG phải string
- nam_nay: giá trị năm hiện tại (VNĐ, float64)
- nam_truoc: giá trị năm trước (VNĐ, float64)

Quy tắc:
- import pandas as pd ở đầu
- Dùng pd.read_csv('data/FILENAME.csv') — đường dẫn tương đối (thay FILENAME bằng tên file thực tế)
- Filter theo ma_so dùng số thực: df[df['ma_so'] == 300.0] KHÔNG dùng '300' hay '300.0'
- Filter theo chi_tieu dùng str.contains hoặc == (chi_tieu là chuỗi)
- Gán kết quả cuối cùng vào biến result (kiểu float)
- Dùng pd.to_numeric(..., errors='coerce') khi cần ép kiểu cột
- Chỉ output code Python thuần, không markdown, không giải thích"""

_SYSTEM_PROMPT_GENERAL = """Bạn sinh Python/pandas code để trả lời câu hỏi từ CSV.

Quy tắc:
- import pandas as pd ở đầu
- Dùng pd.read_csv('data/FILENAME.csv') — đường dẫn tương đối
- Dựa vào profile JSON bên dưới để biết tên cột thực tế, kiểu dữ liệu, giá trị ví dụ — KHÔNG đoán
- Gán kết quả vào biến result (kiểu float); print(result)
- Dùng pd.to_numeric(..., errors='coerce') khi cần ép kiểu
- Kết quả tỉ lệ/hệ số là số thập phân, KHÔNG nhân 100 thành %
- Chỉ output code Python thuần, không markdown, không giải thích"""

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
            pass  # fallback to raw preview on error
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
    """Generate a pandas code string that assigns `result` to answer the question."""
    context_block = "\n\n".join(_table_context(t, data_dir, schema_mode) for t in tables)
    user_msg = f"Câu hỏi: {question}\n\nDữ liệu CSV:\n{context_block}"
    if previous_error:
        user_msg += f"\n\nCode trước bị lỗi khi chạy:\n{previous_error}\n\nHãy viết lại code khắc phục lỗi này."

    system_prompt = _SYSTEM_PROMPT_BCTC if schema_mode == "bctc" else _SYSTEM_PROMPT_GENERAL
    model = init_chat_model(
        model=settings.gemini_model,
        model_provider="google_genai",
        google_api_key=settings.google_api_key,
    )
    response = model.invoke([
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_msg},
    ])
    return _strip_fences(str(response.content))
