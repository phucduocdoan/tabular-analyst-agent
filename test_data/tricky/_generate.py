"""
Generate tricky mock tabular files for profiler regression testing.
Run: uv run python test_data/tricky/_generate.py
"""
from __future__ import annotations

import os
import codecs
from pathlib import Path

HERE = Path(__file__).parent


# ---------------------------------------------------------------------------
# 01 UTF-8 BOM
# ---------------------------------------------------------------------------
def gen_01_utf8_bom():
    content = (
        "mã_nv,họ_tên,phòng_ban,lương\n"
        "NV001,Nguyễn Văn An,Kế toán,15000000\n"
        "NV002,Trần Thị Bình,Nhân sự,12000000\n"
        "NV003,Lê Hoàng Cường,IT,18000000\n"
        "NV004,Phạm Thị Dung,Kinh doanh,14000000\n"
        "NV005,Hoàng Minh Đức,Kế toán,16000000\n"
    )
    path = HERE / "01_utf8_bom.csv"
    path.write_bytes(codecs.BOM_UTF8 + content.encode("utf-8"))
    print(f"  created {path.name}")


# ---------------------------------------------------------------------------
# 02 Semicolon delimiter
# ---------------------------------------------------------------------------
def gen_02_semicolon():
    content = (
        "mã_sp;tên_sản_phẩm;đơn_vị;giá_bán;tồn_kho\n"
        "SP001;Gạo ST25;kg;25000;500\n"
        "SP002;Cà phê Trung Nguyên;gói;85000;200\n"
        "SP003;Nước mắm Phú Quốc;chai;45000;350\n"
        "SP004;Bánh mì Sài Gòn;ổ;8000;1000\n"
        "SP005;Trà Ô Long;hộp;120000;150\n"
    )
    (HERE / "02_semicolon_delim.csv").write_text(content, encoding="utf-8")
    print("  created 02_semicolon_delim.csv")


# ---------------------------------------------------------------------------
# 03 Vietnamese numeric format (1.234.567,89)
# ---------------------------------------------------------------------------
def gen_03_vn_numeric():
    content = (
        "chi_nhanh,doanh_thu_Q1,doanh_thu_Q2,tang_truong\n"
        "Hà Nội,\"1.234.567.890\",\"1.456.789.012\",\"18,0%\"\n"
        "TP.HCM,\"2.345.678.901\",\"2.789.012.345\",\"18,9%\"\n"
        "Đà Nẵng,\"456.789.012\",\"512.345.678\",\"12,2%\"\n"
        "Cần Thơ,\"234.567.890\",\"267.890.123\",\"14,2%\"\n"
        "Hải Phòng,\"345.678.901\",\"389.012.345\",\"12,5%\"\n"
    )
    (HERE / "03_vn_numeric.csv").write_text(content, encoding="utf-8")
    print("  created 03_vn_numeric.csv")


# ---------------------------------------------------------------------------
# 04 Duplicate headers
# ---------------------------------------------------------------------------
def gen_04_dup_headers():
    content = (
        "mã_học_sinh,họ_tên,Toán,Văn,Anh,Toán,Lý,Hóa\n"
        "HS001,Nguyễn An,8.5,7.0,9.0,8.0,7.5,8.0\n"
        "HS002,Trần Bình,7.0,8.5,8.0,7.5,6.5,7.0\n"
        "HS003,Lê Cường,9.0,6.5,7.5,9.5,8.5,8.5\n"
        "HS004,Phạm Dung,6.5,9.0,8.5,6.0,7.0,6.5\n"
        "HS005,Hoàng Đức,8.0,7.5,9.5,8.5,9.0,9.0\n"
    )
    (HERE / "04_dup_headers.csv").write_text(content, encoding="utf-8")
    print("  created 04_dup_headers.csv")


# ---------------------------------------------------------------------------
# 05 Multi-row header (báo cáo tài chính)
# ---------------------------------------------------------------------------
def gen_05_multi_header():
    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Báo cáo"

    # Row 1: preamble title
    ws.merge_cells("A1:F1")
    ws["A1"] = "BÁO CÁO KẾT QUẢ KINH DOANH - QUÝ I/2024"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A1"].alignment = Alignment(horizontal="center")

    # Row 2: blank
    # Row 3: parent header (merged)
    ws.merge_cells("C3:D3")
    ws["C3"] = "Doanh thu"
    ws.merge_cells("E3:F3")
    ws["E3"] = "Chi phí"
    ws["A3"] = "STT"
    ws["B3"] = "Tên chỉ tiêu"
    for cell in ["A3", "B3", "C3", "E3"]:
        ws[cell].font = Font(bold=True)
        ws[cell].fill = PatternFill("solid", fgColor="D9E1F2")

    # Row 4: child header
    ws["A4"] = "STT"
    ws["B4"] = "Tên chỉ tiêu"
    ws["C4"] = "Kỳ này"
    ws["D4"] = "Kỳ trước"
    ws["E4"] = "Kỳ này"
    ws["F4"] = "Kỳ trước"
    for col in "ABCDEF":
        ws[f"{col}4"].font = Font(bold=True)

    # Data rows
    data = [
        (1, "Doanh thu thuần", 5_200_000_000, 4_800_000_000, 3_100_000_000, 2_900_000_000),
        (2, "Giá vốn hàng bán", 3_000_000_000, 2_700_000_000, None, None),
        (3, "Lợi nhuận gộp", 2_200_000_000, 2_100_000_000, None, None),
        (4, "Chi phí bán hàng", None, None, 450_000_000, 400_000_000),
        (5, "Chi phí quản lý", None, None, 320_000_000, 290_000_000),
        (6, "Lợi nhuận trước thuế", 1_430_000_000, 1_410_000_000, None, None),
    ]
    for row_idx, row_data in enumerate(data, start=5):
        for col_idx, val in enumerate(row_data, start=1):
            ws.cell(row=row_idx, column=col_idx, value=val)

    # Subtotal row
    ws["A11"] = "Tổng cộng"
    ws["C11"] = 5_200_000_000
    ws["D11"] = 4_800_000_000
    ws["E11"] = 770_000_000
    ws["F11"] = 690_000_000
    ws["A11"].font = Font(bold=True)

    wb.save(HERE / "05_multi_header_report.xlsx")
    print("  created 05_multi_header_report.xlsx")


# ---------------------------------------------------------------------------
# 06 EAV / key-value survey
# ---------------------------------------------------------------------------
def gen_06_eav():
    content = (
        "field,value\n"
        "survey_id,KS2024-001\n"
        "respondent_name,Nguyễn Thị Lan\n"
        "age,28\n"
        "province,Hà Nội\n"
        "income_bracket,10-20 triệu\n"
        "satisfied_product,Có\n"
        "nps_score,8\n"
        "comment,Sản phẩm tốt nhưng giá hơi cao\n"
        "survey_id,KS2024-002\n"
        "respondent_name,Trần Văn Minh\n"
        "age,35\n"
        "province,TP.HCM\n"
        "income_bracket,20-30 triệu\n"
        "satisfied_product,Không\n"
        "nps_score,4\n"
        "comment,Dịch vụ chậm cần cải thiện\n"
    )
    (HERE / "06_eav_survey.csv").write_text(content, encoding="utf-8")
    print("  created 06_eav_survey.csv")


# ---------------------------------------------------------------------------
# 07 Multi-table in one sheet
# ---------------------------------------------------------------------------
def gen_07_multi_table():
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tổng hợp"

    # Table 1: Nhân viên
    rows1 = [
        ["DANH SÁCH NHÂN VIÊN"],
        ["mã_nv", "họ_tên", "chức_vụ", "lương"],
        ["NV001", "Nguyễn An", "Trưởng phòng", 25_000_000],
        ["NV002", "Trần Bình", "Nhân viên", 12_000_000],
        ["NV003", "Lê Cường", "Nhân viên", 11_000_000],
        [],  # empty separator
        [],
        # Table 2: Dự án
        ["DANH SÁCH DỰ ÁN"],
        ["mã_da", "tên_dự_án", "ngân_sách", "tiến_độ"],
        ["DA001", "Hệ thống ERP", 500_000_000, "75%"],
        ["DA002", "App di động", 200_000_000, "40%"],
        ["DA003", "Cổng thông tin", 150_000_000, "90%"],
    ]
    for row in rows1:
        ws.append(row)

    wb.save(HERE / "07_multi_table_sheet.xlsx")
    print("  created 07_multi_table_sheet.xlsx")


# ---------------------------------------------------------------------------
# 08 Subtotals finance report
# ---------------------------------------------------------------------------
def gen_08_subtotals():
    import openpyxl
    from openpyxl.styles import Font

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Chi phí"

    ws.append(["khoản_mục", "tháng_1", "tháng_2", "tháng_3"])
    ws.append(["Nhóm A: Chi phí nhân sự", None, None, None])
    ws.append(["  Lương cơ bản", 120_000_000, 120_000_000, 125_000_000])
    ws.append(["  Phụ cấp", 15_000_000, 15_000_000, 15_000_000])
    ws.append(["  BHXH", 18_000_000, 18_000_000, 18_750_000])
    ws.append(["Cộng nhân sự", 153_000_000, 153_000_000, 158_750_000])

    ws.append(["Nhóm B: Chi phí vận hành", None, None, None])
    ws.append(["  Thuê văn phòng", 50_000_000, 50_000_000, 50_000_000])
    ws.append(["  Điện nước", 8_000_000, 7_500_000, 8_200_000])
    ws.append(["  Văn phòng phẩm", 3_000_000, 2_800_000, 3_100_000])
    ws.append(["Cộng vận hành", 61_000_000, 60_300_000, 61_300_000])

    ws.append(["Tổng cộng", 214_000_000, 213_300_000, 220_050_000])

    # Bold subtotal rows
    for row_idx in [6, 11, 12]:
        for col in range(1, 5):
            ws.cell(row=row_idx, column=col).font = Font(bold=True)

    wb.save(HERE / "08_subtotals_finance.xlsx")
    print("  created 08_subtotals_finance.xlsx")


# ---------------------------------------------------------------------------
# 09 Merged cells grouping (province → district)
# ---------------------------------------------------------------------------
def gen_09_merged_grouping():
    import openpyxl
    from openpyxl.styles import Font, Alignment

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Dân số"

    ws.append(["tỉnh_thành", "quận_huyện", "dân_số", "diện_tích_km2"])

    data = [
        ("Hà Nội", "Hoàn Kiếm", 178_000, 5.29),
        (None, "Đống Đa", 388_000, 9.96),
        (None, "Ba Đình", 228_000, 9.22),
        ("TP.HCM", "Quận 1", 147_000, 7.73),
        (None, "Quận 3", 187_000, 4.92),
        (None, "Bình Thạnh", 498_000, 20.76),
        ("Đà Nẵng", "Hải Châu", 213_000, 21.27),
        (None, "Thanh Khê", 188_000, 9.54),
    ]

    for idx, row in enumerate(data, start=2):
        ws.append(list(row))

    # Merge province cells
    ws.merge_cells("A2:A4")  # Hà Nội
    ws.merge_cells("A5:A7")  # TP.HCM
    ws.merge_cells("A8:A9")  # Đà Nẵng
    for cell_ref in ["A2", "A5", "A8"]:
        ws[cell_ref].alignment = Alignment(vertical="top")
        ws[cell_ref].font = Font(bold=True)

    wb.save(HERE / "09_merged_grouping.xlsx")
    print("  created 09_merged_grouping.xlsx")


# ---------------------------------------------------------------------------
# 10 Preamble / metadata rows before header
# ---------------------------------------------------------------------------
def gen_10_preamble():
    import openpyxl
    from openpyxl.styles import Font, Alignment

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Danh sách"

    ws.merge_cells("A1:E1")
    ws["A1"] = "CÔNG TY TNHH ABC VIỆT NAM"
    ws["A1"].font = Font(bold=True, size=14)

    ws.merge_cells("A2:E2")
    ws["A2"] = "DANH SÁCH KHÁCH HÀNG THÁNG 03/2024"
    ws["A2"].font = Font(bold=True, size=12)

    ws["A3"] = "Ngày xuất:"
    ws["B3"] = "15/03/2024"
    ws["C3"] = "Người lập:"
    ws["D3"] = "Nguyễn Thị Hoa"

    ws["A4"] = None  # blank row

    ws.append(["mã_kh", "tên_khách_hàng", "điện_thoại", "email", "doanh_số"])
    data = [
        ("KH001", "Công ty CP Thành Công", "0912345678", "info@thanhcong.vn", 125_000_000),
        ("KH002", "Doanh nghiệp TN Phúc Lộc", "0987654321", "phienloc@email.com", 89_000_000),
        ("KH003", "Cửa hàng Minh Anh", "0356789012", "minhanh@gmail.com", 45_000_000),
        ("KH004", "Công ty TNHH Bình Dương", "0278901234", "contact@bd.com", 230_000_000),
        ("KH005", "Hộ kinh doanh Lan Anh", "0345678901", "lananh@yahoo.com", 67_000_000),
    ]
    for row in data:
        ws.append(list(row))

    wb.save(HERE / "10_preamble_title.xlsx")
    print("  created 10_preamble_title.xlsx")


# ---------------------------------------------------------------------------
# 11 Date format variants
# ---------------------------------------------------------------------------
def gen_11_dates():
    content = (
        "mã_giao_dịch,ngày_dd_mm_yyyy,ngày_iso,ngày_dấu_chấm,mô_tả\n"
        "GD001,15/03/2024,2024-03-15,15.03.2024,Mua hàng tháng 3\n"
        "GD002,28/02/2024,2024-02-28,28.02.2024,Thanh toán hóa đơn\n"
        "GD003,01/01/2024,2024-01-01,01.01.2024,Khai trương năm mới\n"
        "GD004,31/12/2023,2023-12-31,31.12.2023,Quyết toán năm\n"
        "GD005,15/06/2024,2024-06-15,15.06.2024,Nộp thuế quý II\n"
        "GD006,Ngày 10 tháng 4 năm 2024,2024-04-10,10.04.2024,Họp đại hội\n"
        "GD007,20/07/2024,2024-07-20,20.07.2024,Ký hợp đồng\n"
    )
    (HERE / "11_date_variants.csv").write_text(content, encoding="utf-8")
    print("  created 11_date_variants.csv")


# ---------------------------------------------------------------------------
# 12 Leading zeros preserved as text (mã số, số điện thoại)
# ---------------------------------------------------------------------------
def gen_12_leading_zeros():
    content = (
        "mã_số_thuế,số_điện_thoại,mã_zip,mã_ngân_hàng,tên_doanh_nghiệp\n"
        "0123456789,0912345678,70000,01234,Công ty TNHH Alpha\n"
        "0987654321,0356789012,10000,00567,Doanh nghiệp Beta\n"
        "0456789012,0278901234,70100,00123,Cửa hàng Gamma\n"
        "0345678901,0987654321,71000,09876,Công ty CP Delta\n"
        "0234567890,0345678901,70200,05432,Hộ kinh doanh Epsilon\n"
    )
    (HERE / "12_leading_zero_id.csv").write_text(content, encoding="utf-8")
    print("  created 12_leading_zero_id.csv")


# ---------------------------------------------------------------------------
# 13 Percentage strings and currency prefix
# ---------------------------------------------------------------------------
def gen_13_pct_currency():
    import openpyxl
    from openpyxl.styles import Font

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "KPI"

    ws.append(["chỉ_tiêu", "giá_trị", "tỷ_lệ_hoàn_thành", "doanh_thu_VND", "ghi_chú"])
    data = [
        ("Doanh số tháng 1", 850_000_000, "85%", "850.000.000 VND", "Đạt KPI"),
        ("Doanh số tháng 2", 920_000_000, "92%", "920.000.000 VND", "Vượt KPI"),
        ("Doanh số tháng 3", 780_000_000, "78%", "780.000.000 VND", "Chưa đạt"),
        ("Chi phí tháng 1", 450_000_000, "112%", "450.000.000 VND", "Vượt budget"),
        ("Chi phí tháng 2", 380_000_000, "95%", "380.000.000 VND", "Trong ngân sách"),
        ("Lợi nhuận Q1", 1_270_000_000, "89%", "1.270.000.000 VND", "Tổng cộng"),
    ]
    for row in data:
        ws.append(list(row))

    wb.save(HERE / "13_percentage_currency.xlsx")
    print("  created 13_percentage_currency.xlsx")


# ---------------------------------------------------------------------------
# 14 Mixed dtype in one column
# ---------------------------------------------------------------------------
def gen_14_mixed_dtype():
    content = (
        "mã_hàng,tên_hàng,số_lượng,đơn_giá,ghi_chú\n"
        "HH001,Gạo ST25,100,25000,\n"
        "HH002,Cà phê,N/A,85000,Hết hàng\n"
        "HH003,Nước mắm,50,45000,\n"
        "HH004,Đường,N/A,N/A,Ngừng kinh doanh\n"
        "HH005,Muối,200,8000,\n"
        "HH006,Bánh mì,TBD,12000,Chờ xác nhận\n"
        "HH007,Trà xanh,75,35000,\n"
        "HH008,Cà phê đặc biệt,,120000,Mới nhập\n"
        "HH009,Bún khô,N/A,18000,\n"
        "HH010,Mì gói,500,5000,\n"
    )
    (HERE / "14_mixed_dtype.csv").write_text(content, encoding="utf-8")
    print("  created 14_mixed_dtype.csv")


# ---------------------------------------------------------------------------
# 15 Formula errors in xlsx
# ---------------------------------------------------------------------------
def gen_15_formula_error():
    import openpyxl
    from openpyxl.styles import Font

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tính toán"

    ws.append(["mã_sp", "doanh_thu", "chi_phí", "lợi_nhuận", "tỷ_suất_LN"])
    data = [
        ("SP001", 500_000_000, 350_000_000, 150_000_000, 0.30),
        ("SP002", 300_000_000, 280_000_000, 20_000_000, 0.067),
        ("SP003", 0, 50_000_000, None, None),   # div-by-zero scenario
        ("SP004", 800_000_000, 600_000_000, 200_000_000, 0.25),
        ("SP005", 150_000_000, 120_000_000, 30_000_000, 0.20),
    ]
    for row in data:
        ws.append(list(row))

    # Simulate formula error value written as string (data_only=True would expose this)
    ws["E3"] = "#DIV/0!"
    ws["D3"] = "#VALUE!"

    # Also add a #REF! error
    ws["B7"] = "#REF!"
    ws["A7"] = "SP006"

    wb.save(HERE / "15_formula_error.xlsx")
    print("  created 15_formula_error.xlsx")


# ---------------------------------------------------------------------------
# 16 Tab-delimited
# ---------------------------------------------------------------------------
def gen_16_tab_delim():
    lines = [
        "mã_sinh_viên\thọ_tên\tkhoa\tnăm_nhập_học\tđiểm_TB",
        "SV001\tNguyễn Văn An\tCNTT\t2021\t3.45",
        "SV002\tTrần Thị Bình\tKinh tế\t2020\t3.72",
        "SV003\tLê Minh Cường\tKỹ thuật\t2022\t3.21",
        "SV004\tPhạm Thị Dung\tY dược\t2021\t3.89",
        "SV005\tHoàng Văn Đức\tLuật\t2019\t3.55",
        "SV006\tVũ Thị Em\tCNTT\t2022\t3.11",
    ]
    (HERE / "16_tab_delimited.csv").write_text("\n".join(lines), encoding="utf-8")
    print("  created 16_tab_delimited.csv")


# ---------------------------------------------------------------------------
# 17 CP1258 encoding (Windows Vietnamese)
# ---------------------------------------------------------------------------
def gen_17_cp1258():
    content = (
        "ma_nhan_vien,ho_ten,bo_phan,luong\n"
        "NV001,Nguyen Van An,Ke toan,15000000\n"
        "NV002,Tran Thi Binh,Nhan su,12000000\n"
        "NV003,Le Hoang Cuong,IT,18000000\n"
    )
    # Write as CP1258 (common from Vietnamese Windows Excel exports)
    try:
        (HERE / "17_cp1258_encoding.csv").write_bytes(content.encode("cp1258"))
        print("  created 17_cp1258_encoding.csv")
    except Exception as e:
        # fallback: latin-1 with ASCII-only content
        (HERE / "17_cp1258_encoding.csv").write_bytes(content.encode("latin-1"))
        print(f"  created 17_cp1258_encoding.csv (latin-1 fallback: {e})")


# ---------------------------------------------------------------------------
# 18 Trailing empty rows and columns
# ---------------------------------------------------------------------------
def gen_18_trailing_empty():
    content = (
        "tên,tuổi,thành_phố,,\n"
        "Lan,25,Hà Nội,,\n"
        "Minh,30,TP.HCM,,\n"
        "Hoa,22,Đà Nẵng,,\n"
        ",,,,\n"
        ",,,,\n"
        ",,,,\n"
    )
    (HERE / "18_trailing_empty.csv").write_text(content, encoding="utf-8")
    print("  created 18_trailing_empty.csv")


# ---------------------------------------------------------------------------
# 19 Multi-sheet xlsx with different schemas
# ---------------------------------------------------------------------------
def gen_19_multi_sheet():
    import openpyxl
    from openpyxl.styles import Font

    wb = openpyxl.Workbook()

    # Sheet 1: Sales
    ws1 = wb.active
    ws1.title = "Doanh_thu"
    ws1.append(["tháng", "khu_vực", "sản_phẩm", "doanh_thu", "số_lượng"])
    sales = [
        ("T01/2024", "Miền Bắc", "Gạo ST25", 125_000_000, 5000),
        ("T01/2024", "Miền Nam", "Cà phê", 89_000_000, 1050),
        ("T02/2024", "Miền Trung", "Nước mắm", 45_000_000, 1000),
        ("T02/2024", "Miền Bắc", "Đường", 67_000_000, 8375),
    ]
    for row in sales:
        ws1.append(list(row))

    # Sheet 2: HR with completely different schema
    ws2 = wb.create_sheet("Nhân_sự")
    ws2.append(["mã_nv", "họ_tên", "ngày_sinh", "phòng_ban", "cấp_bậc", "lương_cơ_bản"])
    hr = [
        ("NV001", "Nguyễn An", "15/05/1985", "Kinh doanh", "Trưởng phòng", 25_000_000),
        ("NV002", "Trần Bình", "20/08/1990", "Kế toán", "Nhân viên", 12_000_000),
        ("NV003", "Lê Cường", "10/03/1992", "IT", "Chuyên viên", 18_000_000),
        ("NV004", "Phạm Dung", "05/11/1988", "Nhân sự", "Nhân viên", 11_000_000),
    ]
    for row in hr:
        ws2.append(list(row))

    # Sheet 3: empty / hidden sheet
    ws3 = wb.create_sheet("Draft")
    ws3.sheet_state = "hidden"
    ws3.append(["test", "data"])
    ws3.append([1, 2])

    wb.save(HERE / "19_multi_sheet.xlsx")
    print("  created 19_multi_sheet.xlsx")


# ---------------------------------------------------------------------------
# 20 Long text / description column
# ---------------------------------------------------------------------------
def gen_20_long_text():
    rows = [
        "mã_phản_ánh,ngày,loại,mô_tả,trạng_thái",
        "PA001,15/03/2024,Khiếu nại,\"Khách hàng phản ánh sản phẩm gạo ST25 mua ngày 10/03/2024 có mùi lạ và màu sắc không đúng như mô tả trên bao bì. Khách hàng yêu cầu đổi trả hoặc hoàn tiền đầy đủ.\",Đang xử lý",
        "PA002,16/03/2024,Góp ý,\"Đề nghị cửa hàng mở thêm quầy thanh toán vào giờ cao điểm buổi chiều từ 17h đến 19h vì thường xuyên phải xếp hàng chờ rất lâu làm mất thời gian của khách.\",Đã tiếp nhận",
        "PA003,17/03/2024,Khiếu nại,\"Giao hàng sai địa chỉ, đơn hàng số ĐH2024-0317 được giao đến địa chỉ 45 Nguyễn Huệ thay vì 45 Nguyễn Du như đã đặt. Yêu cầu bồi thường chi phí vận chuyển.\",Đã giải quyết",
        "PA004,18/03/2024,Khen ngợi,\"Nhân viên Nguyễn Thị Lan đã hỗ trợ nhiệt tình và giải quyết nhanh chóng vấn đề khi sản phẩm bị lỗi. Thái độ phục vụ chuyên nghiệp.\",Đã ghi nhận",
    ]
    (HERE / "20_long_text.csv").write_text("\n".join(rows), encoding="utf-8")
    print("  created 20_long_text.csv")


if __name__ == "__main__":
    print("Generating tricky mock files...")
    gen_01_utf8_bom()
    gen_02_semicolon()
    gen_03_vn_numeric()
    gen_04_dup_headers()
    gen_05_multi_header()
    gen_06_eav()
    gen_07_multi_table()
    gen_08_subtotals()
    gen_09_merged_grouping()
    gen_10_preamble()
    gen_11_dates()
    gen_12_leading_zeros()
    gen_13_pct_currency()
    gen_14_mixed_dtype()
    gen_15_formula_error()
    gen_16_tab_delim()
    gen_17_cp1258()
    gen_18_trailing_empty()
    gen_19_multi_sheet()
    gen_20_long_text()
    print("Done.")
