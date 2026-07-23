# Pattern: Duplicate column header names

## What it represents
A school timetable/grade sheet where the same subject name appears multiple times in the header
(e.g. "Toán" appears twice — once for Semester 1 and once for Semester 2). This is extremely
common in Vietnamese education administration exports.

## Correct profile output should include
- header_row: 0
- format: normal
- columns: ["mã_học_sinh", "họ_tên", "Toán", "Văn", "Anh", "Toán", "Lý", "Hóa"]
  OR with disambiguation: ["mã_học_sinh", "họ_tên", "Toán", "Văn", "Anh", "Toán.1", "Lý", "Hóa"]
- warnings should note duplicate column names
- data_rows: 5

## Current profiler bug triggered
Line 89: `df.columns = [str(v) if pd.notna(v) else f"col_{i}" for i, v in enumerate(header_vals)]`
This creates duplicate string column names (two columns named "Toán"). When pandas is given
duplicate column labels, `df[col]` for a duplicated name returns a DataFrame (multiple columns)
instead of a Series. Line 101: `col_info = self._profile_column(df[col], str(col))` then calls
`_profile_column` with a DataFrame, which causes a crash at line 223:
`non_null.str.replace(...)` — DataFrame has no `.str` accessor. This is one of the known bugs.
The profiler crashes or produces wrong output for any file with duplicate headers.
