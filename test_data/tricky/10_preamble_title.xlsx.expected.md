# Pattern: Preamble / metadata rows before the actual header

## What it represents
Reports where the first 3-4 rows are document metadata: company name, report title, export date,
author. The actual data header appears on row 5 (index 4). Common in Vietnamese công văn exports,
Misa/FAST accounting software exports, and government form submissions.

## Correct profile output should include
- header_row: 4 (0-indexed, the row with "mã_kh", "tên_khách_hàng", etc.)
- format: normal
- preamble rows 0-3 noted in warnings or raw_sample
- columns: ["mã_kh", "tên_khách_hàng", "điện_thoại", "email", "doanh_số"]
- Column "doanh_số": dtype integer
- data_rows: 5

## Current profiler handling
Lines 127-166: `_detect_header_row` scans first 10 rows, scoring each by string-label ratio plus
bold bonus. Row 0 ("CÔNG TY TNHH ABC VIỆT NAM") is bold and all-string → high score. Row 4 (real
header) is also bold and all-string → similar score. The algorithm picks the first row with the
highest score. If the title row scores >= header row, it returns 0 — treating the title as the
header, and all subsequent rows (including the real header) as data. The resulting column names
would be ["CÔNG TY TNHH ABC VIỆT NAM"] (merged cell) instead of ["mã_kh", ...].
The bold_bonus at line 151 actually worsens the problem: title rows are typically bold and large.
