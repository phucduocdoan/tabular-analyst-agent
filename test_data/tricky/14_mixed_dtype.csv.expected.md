# Pattern: Mixed dtype in one column (numeric + sentinel strings + blank)

## What it represents
A column that is conceptually numeric but contains "N/A", "TBD", or empty cells as sentinels for
missing/pending values. Very common in Vietnamese operational data exports from ERP systems where
"N/A" or "Chưa có" fills missing fields instead of NULL.

## Correct profile output should include
- header_row: 0
- format: normal
- Column "số_lượng": dtype should be "mixed" or "string" with note that 60% of values are numeric
  (100, 50, 200, 75, 500) and 40% are "N/A" or blank
  null_pct should reflect actual blanks (empty cells), not "N/A" strings
- Column "đơn_giá": dtype integer or float for the numeric rows, with note about "N/A" rows
- data_rows: 10

## Current profiler handling
Line 213-216: `non_null = series.dropna()` drops actual pandas NaN (empty cells) but "N/A" and
"TBD" are string values — they stay in the series. Line 223: `pd.to_numeric("N/A")` → NaN, so
numeric_ratio drops below 0.7. The column is then classified as dtype=string. While technically
not "wrong", the profile loses the insight that most values ARE numeric. null_pct is also wrong:
an empty cell AND "N/A" string both represent missingness, but only the empty cell increments
null_pct. The examples list will show ["N/A", "TBD", "100", "50"] which hints at the issue but
the profiler provides no explicit "mixed" warning.
