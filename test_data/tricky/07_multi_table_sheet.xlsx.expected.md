# Pattern: Multiple tables in one sheet separated by empty rows

## What it represents
An Excel sheet containing two or more logically separate tables, separated by blank rows. Common
in Vietnamese báo cáo tổng hợp where a manager combines multiple summaries on one sheet. Tables
may have different schemas (e.g. employees + projects side by side or stacked).

## Correct profile output should include
- format: multi-table
- Two sub-tables detected:
  - Table 1: header at row 1, columns ["mã_nv", "họ_tên", "chức_vụ", "lương"], 3 data rows
  - Table 2: header at row 8, columns ["mã_da", "tên_dự_án", "ngân_sách", "tiến_độ"], 3 data rows
- warnings: multiple tables detected, each sub-table described separately

## Current profiler bug triggered
Lines 178-181: `_detect_format` correctly returns "multi-table" when >= 2 all-NaN rows are found.
BUT lines 65-96 in `_profile_sheet`: the `elif` branch for "multi-table" does not exist — the code
falls through to the `else` block at line 86 which treats the entire sheet as a single normal table.
The format field says "multi-table" but the column extraction uses header_row from the full sheet,
mixing data from both tables. The LLM codegen context will have garbage column names and mixed data.
This is one of the known gaps: _detect_format returns "multi-table" but nothing acts on it.
