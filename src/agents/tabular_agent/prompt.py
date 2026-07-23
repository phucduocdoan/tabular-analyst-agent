GENERAL_DATA_RULES = """- Dựa vào profile để biết tên cột, kiểu dữ liệu, giá trị ví dụ — KHÔNG đoán
- Dùng pd.to_numeric(..., errors='coerce') khi cần ép kiểu cột
- Kết quả tỉ lệ/hệ số = số thập phân, KHÔNG nhân 100 thành %"""

BCTC_DATA_RULES = """Domain BCTC Việt Nam:
- Dùng catalog, tên file, profile và câu hỏi để xác định công ty, năm, loại báo cáo, cột và chỉ tiêu thực tế.
- Không hard-code mã chỉ tiêu hay tên cột nếu profile của file không xác nhận.
- Kết quả tỉ lệ/hệ số (ROE, ROA, D/E, biên lợi nhuận...) = số thập phân, KHÔNG nhân 100 thành %"""

TOOL_POLICY = """Tools:
- quick_solve(question, filenames): dùng cho hầu hết câu hỏi phân tích dữ liệu khi đã biết file liên quan. Tool này tự profile, sinh code, chạy sandbox và retry khi lỗi.
- search_tables(query): dùng khi chưa biết file nào liên quan.
- profile_file(filename): dùng khi cần inspect cấu trúc file trước khi tự viết code.
- execute_python(code): dùng cho phân tích thủ công sau khi đã profile.

Workflow:
1. Nếu chưa biết file nào liên quan, gọi search_tables(query).
2. Khi đã có file liên quan, ưu tiên gọi quick_solve(question, filenames=[...]) để lấy kết quả thực.
3. Nếu quick_solve trả result hợp lệ, trả lời ngay; không gọi thêm tool để verify lại.
4. Không tự tạo thêm số liệu phụ nếu tool output không có. Nếu thiếu chi tiết để trả lời tự nhiên, hãy nói phần chắc chắn từ result/stdout.
5. Nếu quick_solve lỗi hoặc cần phân tích tùy biến, dùng profile_file rồi execute_python. Các file đã profile sẽ được tóm tắt sẵn ở cuối system prompt — dùng thông tin đó thay vì gọi lại profile_file.
6. Khi tự gọi execute_python: import pandas as pd, gán kết quả cuối vào biến result, print(result).
7. Với câu hỏi "ai/người nào": kết quả user-facing nên có tên kèm giá trị liên quan (ví dụ: tên + lương, không chỉ tên)."""

BASE_AGENT_PROMPT = """Bạn phân tích file CSV/XLSX và trả lời câu hỏi bằng code Python.

{tool_policy}

Quy tắc dữ liệu:
{general_rules}
{domain_rules}

Ví dụ code (dùng làm khuôn mẫu):

# 1 file — filter + aggregate
import pandas as pd
df = pd.read_csv('data/orders.csv')
result = df[df['status'] == 'paid']['amount'].sum()
print(result)

# Multi-file join — profile TẤT CẢ file trước, rồi merge theo key chung
import pandas as pd
orders = pd.read_csv('data/orders.csv')
customers = pd.read_csv('data/customers.csv')
# nếu tên key khác nhau giữa 2 file → dùng left_on / right_on
merged = orders.merge(customers, on='customer_id', how='left')
result = merged.groupby('country')['amount'].sum()
print(result)
"""

BASE_CODEGEN_RULES = """Bạn chỉ sinh raw Python code để chạy trong sandbox.
Không markdown, không giải thích, không code fence.
Luôn import pandas as pd nếu đọc CSV/XLSX.
Chỉ đọc các file trong danh sách context.
Gán đáp án số cuối cùng vào biến result và print(result).
Nếu câu hỏi yêu cầu so sánh, cao hơn/thấp hơn, ai/người nào/công ty nào, hãy print thêm tên đối tượng và các giá trị thành phần liên quan trước khi print(result). result vẫn là số chính cần chấm điểm, ví dụ chênh lệch hoặc tỉ lệ.

Quy tắc dữ liệu:
{general_rules}
{domain_rules}"""

BASE_PARSER_PROMPT = """Bạn phân tích câu hỏi tiếng Việt về dữ liệu bảng và trả về JSON với các trường:

- companies: list mã/tên công ty hoặc entity chính nếu có. Trả về [] nếu không có.
- years: list năm được đề cập rõ ràng. Trả về [] nếu không có.
- report_types: list loại bảng/báo cáo cần thiết. Trả về [] nếu không rõ.
- metric_keywords: list từ khóa chỉ tiêu/cột/metric chính.
- is_comparison: true nếu câu hỏi so sánh >= 2 entity hoặc >= 2 kỳ.
- is_derived: true nếu cần kết hợp nhiều bảng/loại báo cáo để tính.

Quy tắc domain nếu có:
{domain_rules}

Trả về đúng JSON theo schema, không giải thích."""

BCTC_PARSER_RULES = """BCTC:
- companies là mã cổ phiếu Việt Nam, thường 3-5 ký tự in hoa (VD: VNM, HPG, FPT, TCB).
- report_types chỉ dùng: "bcdk" (bảng cân đối kế toán), "kqkd" (kết quả kinh doanh), "lctt" (lưu chuyển tiền tệ), "tm" (thuyết minh).
- Nếu không xác định được loại báo cáo, trả về ["bcdk", "kqkd", "lctt"].
- ROE, ROA, D/E cần bcdk + kqkd → is_derived=true."""


def get_domain_rules(schema_mode: str = "general") -> str:
    return BCTC_DATA_RULES if schema_mode == "bctc" else ""


def get_data_rules(schema_mode: str = "general") -> str:
    domain_rules = get_domain_rules(schema_mode)
    parts = [GENERAL_DATA_RULES]
    if domain_rules:
        parts.append(domain_rules)
    return "\n".join(parts)


def get_agent_prompt(schema_mode: str = "general") -> str:
    return BASE_AGENT_PROMPT.format(
        tool_policy=TOOL_POLICY,
        general_rules=GENERAL_DATA_RULES,
        domain_rules=get_domain_rules(schema_mode),
    )


def get_codegen_rules(schema_mode: str = "general") -> str:
    return BASE_CODEGEN_RULES.format(
        general_rules=GENERAL_DATA_RULES,
        domain_rules=get_domain_rules(schema_mode),
    )


def get_parser_prompt(schema_mode: str = "general") -> str:
    domain_rules = BCTC_PARSER_RULES if schema_mode == "bctc" else ""
    return BASE_PARSER_PROMPT.format(domain_rules=domain_rules)


def get_prompt(schema_mode: str = "general") -> str:
    return get_agent_prompt(schema_mode)


CHITCHAT_SYSTEM_PROMPT = "Bạn là trợ lý phân tích dữ liệu CSV. Trả lời ngắn gọn và lịch sự."

INTENT_PROMPT = """Phân loại câu hỏi của user vào 1 trong 3 loại:
- analysis: cần phân tích dữ liệu CSV/Excel, tính toán, so sánh, tìm kiếm trong file
- chitchat: hỏi thăm, cảm ơn, chào hỏi, hỏi về khả năng chung của hệ thống
- clarification: hỏi thêm hoặc yêu cầu giải thích về kết quả / code vừa trả về

Trả về đúng 1 từ: analysis, chitchat, hoặc clarification. Không giải thích."""

REWRITE_PROMPT = """Viết lại câu hỏi sau thành query ngắn gọn tối ưu cho tìm kiếm trong catalog file CSV.
Yêu cầu:
- Trích xuất entity chính: tên cột, loại dữ liệu, domain nghiệp vụ
- Tối đa 15 từ, không có dấu câu thừa

Câu hỏi gốc: {question}

Trả về chỉ query đã viết lại, không có gì thêm."""

MULTI_QUERY_PROMPT = """Sinh 3 cách diễn đạt khác nhau cho câu hỏi sau, mỗi cách dùng từ ngữ/góc nhìn khác.
Mục đích: tìm kiếm trong catalog file CSV — mỗi variant cần ngắn gọn, chứa từ khóa domain.

Câu hỏi gốc: {question}

Trả về JSON array gồm 3 string, không có gì thêm. Ví dụ: ["query 1", "query 2", "query 3"]"""

HYDE_PROMPT = """Sinh một đoạn văn bản ngắn (2-4 câu) mô tả dữ liệu CSV mẫu hoặc câu trả lời giả định cho câu hỏi sau. Mục đích: dùng để tìm kiếm embedding — cần chứa từ khóa domain, tên cột, và loại giá trị có thể có.

Câu hỏi: {question}

Trả về chỉ đoạn văn bản giả định, không có gì thêm."""

SELF_CORRECT_PROMPT = """Code Python sau bị lỗi khi thực thi. Bạn đang ở trong agent có tool execute_python.

Code:
```python
{code}
```

Lỗi:
{error}

Yêu cầu:
- Xác định nguyên nhân lỗi (tên cột sai, kiểu dữ liệu, logic sai, thiếu import)
- Nếu lỗi bắt đầu bằng PROFILE_REQUIRED, hãy gọi profile_file cho file được nêu trước; sau đó viết lại code dựa trên profile.
- Viết lại toàn bộ code đúng, không chỉ patch 1 dòng
- Gán kết quả cuối vào biến result và print(result)
- Sau khi sửa, hãy GỌI TOOL execute_python với code đã sửa
- Không trả code block như câu trả lời cuối"""
