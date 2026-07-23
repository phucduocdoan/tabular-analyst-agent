# Pattern: Tab-delimited file with .csv extension

## What it represents
Tab-delimited files saved with .csv extension are common from Vietnamese university systems (SIS
exports), government portals, and database dumps. The file looks like CSV but uses tab as
separator. Naive parsers treat the entire row as one cell.

## Correct profile output should include
- header_row: 0
- format: normal
- columns: ["mã_sinh_viên", "họ_tên", "khoa", "năm_nhập_học", "điểm_TB"]
- Column "năm_nhập_học": dtype integer, range 2019-2022
- Column "điểm_TB": dtype float, range 3.11-3.89
- data_rows: 6

## Current profiler bug triggered
Line 24: `pd.read_csv(path, header=None, dtype=str)` — default sep=",". With tab data, each row
becomes one long string: "SV001\tNguyễn Văn An\tCNTT\t2021\t3.45". The profiler sees 1 column
with string dtype. No delimiter sniffing is performed. The sep='\\t' must be detected from content
before reading. This is a complete miss — profile will show 1 column of garbled text.
