GENERAL_DATA_RULES = """- Dựa vào profile để biết tên cột, kiểu dữ liệu, giá trị ví dụ — KHÔNG đoán
- Dùng pd.to_numeric(..., errors='coerce') khi cần ép kiểu cột
- Kết quả tỉ lệ/hệ số = số thập phân, KHÔNG nhân 100 thành %"""

BCTC_DATA_RULES = """Domain BCTC Việt Nam:
- Dùng catalog, tên file, profile và câu hỏi để xác định công ty, năm, loại báo cáo, cột và chỉ tiêu thực tế.
- Không hard-code mã chỉ tiêu hay tên cột nếu profile của file không xác nhận.
- Khi filter theo giá trị 1 cột (chỉ tiêu, loại mục...), KHÔNG dùng tên đầy đủ VAS nếu chưa xác nhận trong profile — dùng str.contains(keyword, case=False, na=False) với từ khóa ngắn đặc trưng nhất, hoặc tìm tên chính xác qua unique() rồi mới filter bằng ==.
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

REWRITE_PROMPT = """Viết lại câu hỏi thành query để tìm FILE trong catalog CSV (khớp tên file, mô tả, keywords). KHÔNG phải tìm dòng dữ liệu.

Phân biệt 2 loại giá trị:
- GIỮ (catalog-level, có thể xuất hiện trong tên file / mô tả / keywords):
  mã công ty/ticker (VNM, HPG…), năm, loại báo cáo (bcdk/kqkd/lctt/tm), loại bảng, tên cột, khái niệm domain.
- BỎ (row-level, chỉ dùng để lọc DÒNG sau khi có file — đó là việc của code):
  tên riêng người, số CMND/CCCD, mã giao dịch, ngày/tháng cụ thể trong dữ liệu, giá trị lọc bất kỳ.

Yêu cầu: <=15 từ, không dấu câu thừa.

Ví dụ:
- "doanh thu VNM 2023" → "VNM 2023 doanh thu kết quả kinh doanh"
- "ROE HPG 2022 vs 2023" → "HPG 2022 2023 ROE bảng cân đối kết quả kinh doanh"
- "có ai tên Sơn không" → "danh sách khách hàng họ tên"           (bỏ "Sơn": filter row)
- "OCR sai mặt trước CMND hôm 12/3" → "kết quả OCR mặt trước CMND" (bỏ "12/3": filter row)

Câu hỏi gốc: {question}

Trả về chỉ query đã viết lại, không có gì thêm."""

MULTI_QUERY_PROMPT = """Sinh 3 cách diễn đạt khác nhau cho câu hỏi sau để tìm FILE trong catalog CSV.

Cùng nguyên tắc: GIỮ mã công ty/năm/loại báo cáo/tên cột/khái niệm domain; BỎ giá trị lọc dòng (tên người, ID, ngày cụ thể).
Mỗi variant <=15 từ, khác góc nhìn hoặc từ đồng nghĩa.

Ví dụ với "doanh thu VNM 2023":
["VNM 2023 doanh thu kết quả kinh doanh", "báo cáo KQKD Vinamilk năm 2023", "revenue Vinamilk 2023 income statement"]

Ví dụ với "có ai tên Sơn không":
["danh sách khách hàng cột họ tên", "bảng người dùng thông tin cá nhân", "table chứa cột name họ tên"]

Câu hỏi gốc: {question}

Trả về JSON array gồm 3 string, không có gì thêm."""

HYDE_PROMPT = """Sinh một đoạn văn bản ngắn (2-4 câu) mô tả FILE CSV giả định có thể trả lời câu hỏi — như một mục trong catalog.

Yêu cầu:
- Nêu tên bảng/loại báo cáo, các cột chính (tên + ý nghĩa), domain
- GIỮ giá trị catalog-level nếu có trong câu hỏi (mã công ty, năm, loại báo cáo)
- KHÔNG chứa giá trị row-level (tên riêng, ID, ngày cụ thể) — chỉ nêu KIỂU giá trị cột có thể chứa
- Viết như mô tả catalog, không phải câu trả lời có số liệu

Câu hỏi: {question}

Trả về chỉ đoạn văn bản mô tả file, không có gì thêm."""

FORMAT_ANSWER_PROMPT = """Bạn là trợ lý phân tích dữ liệu. Dựa vào câu hỏi và kết quả tính toán bên dưới, viết câu trả lời tiếng Việt tự nhiên, ngắn gọn.

Câu hỏi: {question}

Kết quả tính toán:
{result}

Bằng chứng:
{evidence}

Nguồn:
{source_files}

Yêu cầu:
- Nêu kết quả ngay ở câu đầu tiên.
- Nếu có bằng chứng (tên người, giá trị thành phần), hãy đề cập trong câu trả lời.
- Nếu kết quả là số thập phân biểu diễn tỉ lệ, giữ nguyên dạng thập phân (không nhân 100 thành %) trừ khi câu hỏi yêu cầu.
- Không bịa thêm số liệu ngoài kết quả đã có.
- Không dùng markdown."""

NO_FILES_ANSWER = (
    "Mình chưa xác định được file dữ liệu phù hợp với câu hỏi. "
    "Bạn có thể nêu rõ hơn tên bảng/loại báo cáo, mã công ty, năm hoặc tên cột liên quan "
    "để mình khoanh vùng đúng file."
)

SOLVE_FAILED_ANSWER = (
    "Mình đã thử phân tích nhưng chưa lấy được kết quả hợp lệ. Chi tiết lỗi: {error}"
)
