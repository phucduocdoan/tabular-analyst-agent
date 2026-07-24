from __future__ import annotations

from agents.tabular_agent.prompt import GENERAL_DATA_RULES, get_domain_rules

CODEGEN_SYSTEM_PROMPT = """Bạn chỉ sinh raw Python code để chạy trong sandbox.
Không markdown, không giải thích, không code fence.
Luôn import pandas as pd nếu đọc CSV/XLSX.
Chỉ đọc các file trong danh sách context.
Gán đáp án cuối cùng vào biến `result`. `result` có thể là số, boolean, chuỗi, danh sách, hoặc dict tuỳ câu hỏi (VD: số cho tổng/tỉ lệ, boolean cho câu có/không, danh sách cho câu ai/những dòng nào). Luôn `print(result)` cuối cùng, và print thêm bằng chứng (tên đối tượng, giá trị thành phần) TRƯỚC dòng print(result).

Quy tắc dữ liệu:
{general_rules}
{domain_rules}"""

REPAIR_SUFFIX = """

Code trước bị lỗi. Hãy viết lại TOÀN BỘ code đúng (không diff, không patch).
Code lỗi:
{previous_code}

Lỗi:
{previous_error}"""


def get_codegen_system(schema_mode: str = "general") -> str:
    return CODEGEN_SYSTEM_PROMPT.format(
        general_rules=GENERAL_DATA_RULES,
        domain_rules=get_domain_rules(schema_mode),
    )
