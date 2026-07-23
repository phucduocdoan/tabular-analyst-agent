# Pattern: Multiple date format variants in one file

## What it represents
Vietnamese date data appears in many formats: dd/mm/yyyy (most common), dd.mm.yyyy (German-style
used in some forms), yyyy-mm-dd (ISO, from systems), and Vietnamese natural language format
"Ngày 10 tháng 4 năm 2024". A file may contain different formats in different columns, or even
mixed formats in the same column.

## Correct profile output should include
- header_row: 0
- format: normal
- Column "ngày_dd_mm_yyyy": dtype datetime, parsed correctly as DAY-first
- Column "ngày_iso": dtype datetime, parsed correctly (ISO format is unambiguous)
- Column "ngày_dấu_chấm": dtype datetime (dd.mm.yyyy style)
- Column "mô_tả": dtype string
- Note: "Ngày 10 tháng 4 năm 2024" in ngày_dd_mm_yyyy column → DOES NOT match date regex → classified as string

## Current profiler handling
Lines 233-245: `_DATE_PATTERN` regex `r"\d{1,4}[-/]\d{1,2}[-/]\d{1,4}|\d{2}/\d{2}/\d{4}"` matches
dd/mm/yyyy but NOT dd.mm.yyyy (uses period, not in pattern). The dot-separated column will be
classified as string instead of datetime. Vietnamese natural language dates ("Ngày X tháng Y năm Z")
are completely unhandled. The `dayfirst=True` parameter at line 237 handles dd/mm/yyyy correctly
IF the regex matches, but the regex is too narrow.
