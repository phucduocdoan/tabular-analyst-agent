# Pattern: Multi-row / merged headers (báo cáo tài chính)

## What it represents
Vietnamese financial reports use 2-3 header rows: a preamble title, then a parent group header
with merged cells (e.g. "Doanh thu" spanning 2 columns), then child sub-headers (e.g. "Kỳ này",
"Kỳ trước"). This pattern is universal in báo cáo tài chính, báo cáo quyết toán ngân sách,
and government statistical tables.

## Correct profile output should include
- header_row: should be identified as 3 (0-indexed row 3 = row 4 in Excel, the child header row)
  OR 2 (0-indexed) if treating parent+child together
- format: normal
- Preamble rows 0-2 should be noted in warnings
- Columns: ["STT", "Tên chỉ tiêu", "Kỳ này (DT)", "Kỳ trước (DT)", "Kỳ này (CP)", "Kỳ trước (CP)"]
  (LLM should be told parent-child relationship)
- subtotal_rows should include the "Tổng cộng" row
- warnings should note multi-row header structure

## Current profiler bug triggered
Line 63: `header_row = self._detect_header_row(df_raw, ws)` — only detects a SINGLE header row.
The scoring at lines 132-165 picks whichever row has the highest string-label ratio. Row 1
(preamble title) is bold and has text → likely to score highest. The actual data header (row 3)
may be ignored, causing all data to be treated as rows. No mechanism exists to detect or report
multi-row header structures. The codegen context will have wrong column names and wrong data_rows.
