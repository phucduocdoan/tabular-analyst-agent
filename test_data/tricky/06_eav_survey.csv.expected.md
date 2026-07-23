# Pattern: EAV (Entity-Attribute-Value) / key-value long format

## What it represents
Survey data stored in EAV format: each row is a (field_name, field_value) pair for one question.
Multiple respondents are concatenated vertically, separated only by repeating the "survey_id" key.
Common in form exports, config dumps, and some Vietnamese survey tools.

## Correct profile output should include
- format: eav
- field_col: 0 (the "field" column)
- value_col: 1 (the "value" column)
- field_names sample: ["survey_id", "respondent_name", "age", "province", ...]
- header_row: None (EAV format, read with header=None)
- search_hint should be included showing how to filter by field name
- warnings: EAV format explanation

## Current profiler handling
The profiler has EAV detection at lines 168-182 (_detect_format). It checks col0_nan_ratio > 0.3
AND col1_nunique < 15. For this file col0 ("field") has no NaN values (ratio=0), so the EAV
heuristic FAILS and the file is classified as "normal". The profiler then treats "field" and
"value" as normal columns, misses the entity structure entirely, and reports misleading dtypes.
This is a partial gap: the EAV logic exists but the trigger condition is wrong for this common case.
