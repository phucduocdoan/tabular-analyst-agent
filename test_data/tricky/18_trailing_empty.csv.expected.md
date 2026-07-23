# Pattern: Trailing empty rows and empty columns

## What it represents
Files exported from Excel where the user selected a range larger than the data, resulting in
trailing empty rows and/or trailing empty columns (NaN-only). These inflate data_rows count,
cause empty column profiles, and trigger misleading null_pct warnings.

## Correct profile output should include
- header_row: 0
- format: normal
- columns: ["tên", "tuổi", "thành_phố"] (the 2 trailing empty columns should be excluded OR
  noted as empty columns with null_pct=1.0)
- data_rows: 3 (NOT 6 — the trailing empty rows should not count)
- warnings: up to 3 "Column 'col_N' is 100% null" warnings for empty trailing columns

## Current profiler handling
Line 24: pandas read_csv drops fully-empty trailing rows by default (trailing NaN rows). However
explicit empty lines (just commas ",,,") ARE read as rows — they become all-NaN rows and inflate
data_rows. Lines 99-105: empty columns (null_pct=1.0 > 0.9) trigger null warnings, up to 3.
Column names for empty trailing cols will be "col_3" and "col_4" (from line 89 fallback).
The data_rows count at line 107 includes the empty rows, so it reports 6 instead of 3.
Partially handled: null warnings appear, but data_rows is wrong.
