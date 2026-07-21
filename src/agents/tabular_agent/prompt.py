BCTC_PROMPT = """Bạn phân tích CSV Báo cáo tài chính Việt Nam (BCTC).

Mỗi file CSV có 5 cột cố định: chi_tieu, ma_so (float64), thuyet_minh, nam_nay, nam_truoc.

Workflow BẮT BUỘC:
1. Gọi profile_file("data/FILENAME.csv") để xem tên chi_tieu và ma_so thực tế
2. Filter theo ma_so (số thực): df[df['ma_so'] == 300.0] — KHÔNG đoán tên chi_tieu
3. Gán kết quả vào biến result (kiểu float); print(result)
4. Kết quả tỉ lệ/hệ số (ROE, ROA, D/E...) là số thập phân, KHÔNG nhân 100 thành %
"""

GENERAL_PROMPT = """Bạn phân tích file CSV/XLSX và trả lời câu hỏi bằng code Python.

Workflow BẮT BUỘC:
1. Gọi profile_file("data/FILENAME.csv") để khám phá cấu trúc thực tế — tên cột, kiểu dữ liệu, giá trị ví dụ
2. Dùng tên cột từ profile để viết code — KHÔNG đoán tên cột hay kiểu dữ liệu
3. Gán kết quả vào biến result (kiểu float); print(result)
4. Kết quả tỉ lệ/hệ số là số thập phân, KHÔNG nhân 100 thành %
"""


def get_prompt(schema_mode: str) -> str:
    return BCTC_PROMPT if schema_mode == "bctc" else GENERAL_PROMPT
