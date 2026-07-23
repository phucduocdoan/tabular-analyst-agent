# Pattern: Percentage strings and currency prefix text

## What it represents
Business KPI reports where percentage columns contain "85%", "112%" (text strings), and revenue
columns contain "850.000.000 VND" (number + unit suffix as text). The profiler must recognize
these as numeric-with-unit rather than free text, and provide meaningful min/max rather than
treating them as opaque strings.

## Correct profile output should include
- header_row: 0
- format: normal
- Column "tỷ_lệ_hoàn_thành": dtype should be "percentage_string" or "string" with examples ["85%", "92%"]
  and ideally note that numeric value range is 78-112
- Column "doanh_thu_VND": dtype string (or "currency_string"), examples contain VND suffix
  ideally note underlying numeric range
- Column "giá_trị": dtype integer (numeric column from xlsx)
- data_rows: 6

## Current profiler handling
Lines 222-230: The numeric check does `str.replace(",", "").str.replace(".", "")` then `pd.to_numeric`.
For "85%", stripping separators gives "85%", which is not numeric → classified as string.
For "850.000.000 VND", stripping gives "850000000 VND" which is not numeric → string.
No recognition of percentage or currency patterns. min/max/mean are absent for these columns.
The codegen LLM will not know to strip "%" or " VND" before doing arithmetic.
