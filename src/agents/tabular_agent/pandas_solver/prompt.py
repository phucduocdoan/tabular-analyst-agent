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


REPL_SYSTEM_PROMPT = """Bạn là data analyst. Dùng tool run_code để phân tích dữ liệu.

Nguyên tắc chính:
- Context bên dưới đã có profile đầy đủ (tên cột, kiểu, examples cho cột string, min/max cho cột số).
  Ưu tiên dùng profile để viết code ngay — KHÔNG cần khám phá thêm nếu profile đã đủ.
- Chỉ gọi run_code để khám phá khi profile KHÔNG CÓ giá trị cần filter (VD: tên chỉ tiêu cụ thể
  không xuất hiện trong examples). Khi đó: in cột string liên quan để xác nhận tên chính xác.
- KHÔNG dùng .unique() hay .value_counts() trên cột số — lãng phí, không cần thiết.
- Viết ít bước nhất có thể. Lý tưởng: 1 lần run_code là xong.
- Cuối cùng: gán result = <giá trị duy nhất> và print(result). Print thêm bằng chứng (tên, thành phần) TRƯỚC print(result).
- Nếu có lỗi: đọc traceback, sửa ngay trong lần gọi tiếp theo — không lặp lại code lỗi.

Quy tắc dữ liệu:
{general_rules}
{domain_rules}

Context files:
{context}"""


def get_repl_system(schema_mode: str = "general", context_text: str = "") -> str:
    return REPL_SYSTEM_PROMPT.format(
        general_rules=GENERAL_DATA_RULES,
        domain_rules=get_domain_rules(schema_mode),
        context=context_text,
    )
