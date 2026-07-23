# Pattern: Merged cells acting as row grouping (province → district)

## What it represents
Excel files where the first column has province/region values in merged cells spanning multiple
rows, with district-level detail in subsequent rows. Common in Vietnamese địa phương statistics,
population data, and regional sales reports. Without _unmerge, NaN propagates to child rows.

## Correct profile output should include
- header_row: 0
- format: normal
- columns: ["tỉnh_thành", "quận_huyện", "dân_số", "diện_tích_km2"]
- Column "tỉnh_thành": dtype string, examples ["Hà Nội", "TP.HCM", "Đà Nẵng"] (NOT NaN-padded)
- Column "dân_số": dtype integer
- data_rows: 8

## Current profiler handling
Lines 45-57: `_unmerge` fills merged cell ranges by propagating the top-left value. This is
correctly implemented for xlsx. After unmerge, "Hà Nội" fills rows 2-4 and "TP.HCM" fills rows
5-7. The profile will correctly show the province column as string with 3 unique values.
Status: HANDLED correctly for xlsx. For CSV exports of merged-cell sheets (where NaN is the
exported value), the profiler has no fill-forward logic — this is a gap for CSV versions of
the same pattern.
