# Pattern: Multi-sheet xlsx with different schemas per sheet

## What it represents
An xlsx workbook where each sheet has a completely different schema: Sheet 1 is sales data,
Sheet 2 is HR data, Sheet 3 is a hidden draft. Multi-sheet workbooks are the norm for
Vietnamese báo cáo tổng hợp and management dashboards.

## Correct profile output should include
- file_type: xlsx
- sheets: list of 3 (or 2 visible) sheet profiles
- Sheet "Doanh_thu": columns ["tháng", "khu_vực", "sản_phẩm", "doanh_thu", "số_lượng"], 4 data rows
- Sheet "Nhân_sự": columns ["mã_nv", "họ_tên", "ngày_sinh", "phòng_ban", "cấp_bậc", "lương_cơ_bản"], 4 data rows
- Sheet "Draft": should be noted as hidden in warnings, OR excluded
- The downstream grounding.py iterates `profile.get("sheets") or []` at line 79 — correctly handles multi-sheet

## Current profiler handling
Lines 36-42: `_profile_xlsx` correctly iterates all sheet names from ExcelFile.sheet_names and
profiles each. Hidden sheets (ws3 with sheet_state="hidden") ARE included in xl.sheet_names and
will be profiled (not excluded). No warning about hidden sheets is generated. The profile output
will contain 3 sheet entries including the hidden "Draft" sheet. The downstream grounding.py
handles multiple sheets correctly. This is mostly handled except for the hidden sheet warning.
