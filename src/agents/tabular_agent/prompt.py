GENERAL_DATA_RULES = """- Dựa vào profile để biết tên cột, kiểu dữ liệu, giá trị ví dụ — KHÔNG đoán
- Dùng pd.to_numeric(..., errors='coerce') khi cần ép kiểu cột
- Kết quả tỉ lệ/hệ số = số thập phân, KHÔNG nhân 100 thành %"""

BCTC_DATA_RULES = """Domain BCTC Việt Nam:
- Dùng catalog, tên file, profile và câu hỏi để xác định công ty, năm, loại báo cáo, cột và chỉ tiêu thực tế.
- Không hard-code mã chỉ tiêu hay tên cột nếu profile của file không xác nhận.
- Kết quả tỉ lệ/hệ số (ROE, ROA, D/E, biên lợi nhuận...) = số thập phân, KHÔNG nhân 100 thành %"""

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


def get_parser_prompt(schema_mode: str = "general") -> str:
    domain_rules = BCTC_PARSER_RULES if schema_mode == "bctc" else ""
    return BASE_PARSER_PROMPT.format(domain_rules=domain_rules)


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

FORMAT_ANSWER_PROMPT = """Bạn là trợ lý phân tích dữ liệu. Dựa vào câu hỏi và kết quả tính toán bên dưới, viết câu trả lời tiếng Việt tự nhiên, ngắn gọn.

Câu hỏi: {question}

Kết quả tính toán:
{result}

Yêu cầu:
- Nêu kết quả ngay ở câu đầu tiên.
- Nếu kết quả là số thập phân biểu diễn tỉ lệ, giữ nguyên dạng thập phân (không nhân 100 thành %) trừ khi câu hỏi yêu cầu.
- Không bịa thêm số liệu ngoài kết quả đã có.
- Không dùng markdown."""

NO_FILES_ANSWER = (
    "Mình chưa tìm được file dữ liệu phù hợp với câu hỏi. "
    "Bạn có thể mô tả rõ hơn (tên bảng, cột, khoảng thời gian) hoặc kiểm tra lại catalog dữ liệu."
)

SOLVE_FAILED_ANSWER = (
    "Mình đã thử phân tích nhưng chưa lấy được kết quả hợp lệ. Chi tiết lỗi: {error}"
)
