# Pattern: Semicolon delimiter

## What it represents
CSV file using semicolon (`;`) as field separator instead of comma. Standard in France, Germany,
and Vietnamese government/finance exports where decimal comma would conflict with CSV comma.

## Correct profile output should include
- header_row: 0
- format: normal
- columns: ["mã_sp", "tên_sản_phẩm", "đơn_vị", "giá_bán", "tồn_kho"]
- Column "giá_bán": dtype integer, range 8000–120000
- Column "tồn_kho": dtype integer, range 150–1000
- data_rows: 5

## Current profiler bug triggered
Line 24: `pd.read_csv(path, header=None, dtype=str)` — no `sep` parameter. Pandas uses comma by
default. The entire file will be read as 1-column data: each row becomes a single string like
"SP001;Gạo ST25;kg;25000;500". The profiler will then see 1 column, dtype=string with long
concatenated values. The LLM codegen context will be completely wrong — generated pandas code
will not parse columns correctly.
