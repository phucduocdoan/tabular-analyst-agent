# Pattern: Mid-data subtotal / grand total rows (báo cáo chi phí)

## What it represents
A finance/cost report where subtotal rows appear mid-data with labels like "Cộng nhân sự",
"Cộng vận hành", "Tổng cộng". These rows must be excluded from aggregation (e.g. SUM would
double-count if subtotals are included). Very common in Vietnamese kế toán exports.

## Correct profile output should include
- header_row: 0
- format: normal
- subtotal_rows: [5, 10, 11] (0-indexed in the data portion, i.e. the "Cộng..." rows)
- warnings: "Subtotal rows at index [...] — exclude from aggregation"
- data_rows: total rows minus subtotal rows
- Column "khoản_mục": dtype string
- Columns "tháng_1", "tháng_2", "tháng_3": dtype integer

## Current profiler handling
Lines 201-211: `_detect_subtotal_rows` searches columns[:3] for VN subtotal keywords. The regex
at line 202-204 includes "tổng|cộng|total|subtotal". This works correctly for "Cộng nhân sự",
"Cộng vận hành", and "Tổng cộng". However it also scans group header rows like "Nhóm A: Chi phí
nhân sự" which contain no keyword — those are fine. The subtotal detection is mostly correct here,
but may miss subtotals in columns beyond index 2 (only first 3 columns scanned).
Status: mostly handled, but limited to first 3 columns.
