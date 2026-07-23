# Pattern: Non-UTF-8 encoding (CP1258 / Windows Vietnamese)

## What it represents
Files exported from older Vietnamese Windows software (Access, old Excel versions, Foxpro) using
CP1258 (Windows Vietnamese code page) or CP1252/latin-1 encoding. Vietnamese characters are
encoded differently than UTF-8. Reading as UTF-8 produces mojibake or UnicodeDecodeError.

## Correct profile output should include
- header_row: 0
- format: normal
- columns: ["ma_nhan_vien", "ho_ten", "bo_phan", "luong"] (ASCII content here, would work)
- For a file with actual Vietnamese characters in CP1258: column names and values must be decoded
  correctly, not as mojibake like "Nguy?n" or "Nguy\xebn"
- data_rows: 3

## Current profiler bug triggered
Line 24: `pd.read_csv(path, header=None, dtype=str)` — no encoding parameter. Pandas uses
system default (usually UTF-8). For CP1258-encoded files with non-ASCII Vietnamese characters,
this raises UnicodeDecodeError, which bubbles up from `_profile_csv` and is caught by
GeneralCatalogBuilder at line 107, producing a silent failure with empty description.
This file uses ASCII-only content so it happens to work, but any file with actual Vietnamese
text in CP1258 would fail completely. No encoding detection or fallback is implemented.
