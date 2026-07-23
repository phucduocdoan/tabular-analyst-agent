# Pattern: Vietnamese numeric format (1.234.567,89)

## What it represents
Vietnamese/European convention uses period as thousands separator and comma as decimal separator,
e.g. "1.234.567.890" means 1,234,567,890 (one billion). The file also contains percentage strings
like "18,0%" which use comma as decimal. This is the inverse of US/EN format.

## Correct profile output should include
- header_row: 0
- format: normal
- columns: ["chi_nhanh", "doanh_thu_Q1", "doanh_thu_Q2", "tang_truong"]
- Column "doanh_thu_Q1": dtype integer (or float), representing values in billions range
  (e.g. 1234567890 for "1.234.567.890")
- Column "tang_truong": dtype string (percentage), examples ["18,0%", "18,9%"]
- data_rows: 5

## Current profiler bug triggered
Line 223: `non_null.str.replace(",", "").str.replace(".", "")` strips BOTH separators blindly.
For "1.234.567.890" this yields "1234567890" which happens to be correct for VN thousands-sep.
BUT for a mixed file containing "1.5" (EN decimal like 1.5), stripping both gives "15" which is
wrong (1.5 becomes 15). For percentage strings "18,0%", the numeric conversion fails (%) so they
are correctly classified as string — but min/max/mean are missing.
The profiler cannot distinguish EN vs VN numeric format. A VN number "1.234" (meaning 1234) and
an EN number "1.234" (meaning 1.234 = one and a quarter) are treated identically by stripping
both separators, producing different wrong results in each case.
