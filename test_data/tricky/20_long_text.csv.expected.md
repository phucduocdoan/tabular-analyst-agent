# Pattern: Long text / description cells (báo cáo mô tả)

## What it represents
Files containing free-text description fields with 100-300 character cells. Common in customer
complaint logs, audit reports, and meeting minutes. The profiler must not break on long text,
and should truncate examples sensibly so the LLM codegen context is not flooded with wall-of-text.

## Correct profile output should include
- header_row: 0
- format: normal
- columns: ["mã_phản_ánh", "ngày", "loại", "mô_tả", "trạng_thái"]
- Column "mô_tả": dtype string, unique_count=4, examples truncated to reasonable length
- Column "loại": dtype string, examples ["Khiếu nại", "Góp ý", "Khen ngợi"]
- Column "trạng_thái": dtype string, examples ["Đang xử lý", "Đã tiếp nhận", "Đã giải quyết"]
- data_rows: 4

## Current profiler handling
Lines 248-250: `examples = non_null.dropna().unique()[:20].tolist()` — keeps up to 20 unique
values but does NOT truncate the length of each example. For the "mô_tả" column, each example
is ~200-300 chars. With 4 examples × ~250 chars = ~1000 chars just for examples in one column.
The compact_profile in general.py (line 29) takes only `c["examples"][:3]`, limiting to 3 examples,
but still no length cap. The grounding.py at line 92 takes `col.get("examples", [])[:8]`.
The profile JSON for long-text columns is bulky. No truncation of individual example strings
is performed. This is a missing quality-of-life feature, not a crash bug.
