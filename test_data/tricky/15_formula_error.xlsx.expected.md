# Pattern: Formula errors in xlsx cells (#DIV/0!, #VALUE!, #REF!)

## What it represents
Excel formulas that resulted in errors are stored as special error values. When reading with
`data_only=True` (openpyxl), formula cells return None or the error string. A cell showing
#DIV/0! in Excel may be read as None or as the literal string "#DIV/0!". This corrupts numeric
column statistics.

## Correct profile output should include
- header_row: 0
- format: normal
- Column "lợi_nhuận": dtype integer for most rows, but row 2 (index 2) is None/error → null_pct > 0
- Column "tỷ_suất_LN": dtype float for most rows, but row 2 is "#DIV/0!" string
  warnings should mention formula error strings detected
- Column "doanh_thu": row 5 (index 5) is "#REF!" — column should still be mostly numeric
- data_rows: 5 (or 6 if error row counts)

## Current profiler handling
Line 31: `openpyxl.load_workbook(path, data_only=True)` correctly reads formula results.
For cells with errors, openpyxl returns the literal error string "#DIV/0!" as a string value.
Line 223: `pd.to_numeric("#DIV/0!")` → NaN, so error cells count as non-numeric.
If enough error cells exist, numeric_ratio drops below 0.7 and the column is misclassified
as "string" dtype with examples like ["#DIV/0!", "0.3", "0.067"]. No warning is issued about
formula errors. The profiler should detect error-string patterns and warn.
