# Pattern: Leading zeros preserved as text (mã số thuế, số điện thoại)

## What it represents
Vietnamese identifier columns: tax codes (mã số thuế) are 10-digit strings starting with 0,
phone numbers start with 0, ZIP codes (like "70000"), and bank branch codes all have leading
zeros that are meaningful. Excel and naive parsers strip leading zeros, turning "0912345678"
into 912345678 (wrong).

## Correct profile output should include
- header_row: 0
- format: normal
- Column "mã_số_thuế": dtype string (NOT integer), examples preserve leading "0"
- Column "số_điện_thoại": dtype string (NOT integer), examples like "0912345678"
- Column "mã_zip": dtype string (NOT integer), examples like "70000"
- Column "mã_ngân_hàng": dtype string, examples like "01234", "00567"
- data_rows: 5

## Current profiler handling
Line 24: `pd.read_csv(path, header=None, dtype=str)` — reading all columns as str preserves
leading zeros correctly. Lines 222-230: numeric detection checks if the string parses as float.
"0912345678" becomes 912345678.0 when parsed numerically (stripping the leading zero conceptually).
The profiler will classify "số_điện_thoại" as dtype=integer and report min=278901234, max=987654321
— losing the "0" prefix completely. Codegen context will suggest df["số_điện_thoại"].astype(int),
which is wrong for phone numbers.
