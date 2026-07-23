# Pattern: UTF-8 with BOM encoding

## What it represents
A CSV file exported from Excel with a UTF-8 BOM prefix (0xEF 0xBB 0xBF). This is the most common
export format from Vietnamese Windows Excel installations. The BOM causes pandas to treat the first
column name as "﻿mã_nv" instead of "mã_nv".

## Correct profile output should include
- header_row: 0
- format: normal
- columns: ["mã_nv", "họ_tên", "phòng_ban", "lương"] (NO BOM prefix in column name)
- Column "lương": dtype integer, min=12000000, max=18000000
- data_rows: 5

## Current profiler bug triggered
Line 24 in profiler.py: `pd.read_csv(path, header=None, dtype=str)` — no `encoding` parameter specified.
Pandas will auto-detect UTF-8, which handles the BOM correctly on most systems, BUT only because
pandas uses "utf-8-sig" detection internally for CSV. However the first column name will appear
as "﻿mã_nv" if the detected encoding is plain "utf-8" without sig handling.
The profiler has no encoding fallback logic at all (line 24). If pandas fails to auto-detect, the
entire file load crashes with a UnicodeDecodeError, which bubbles up silently in GeneralCatalogBuilder
(catches Exception at line 107 of general.py) and produces an empty catalog entry.
