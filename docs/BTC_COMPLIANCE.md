# BTC Compliance & Competition Readiness

Đối chiếu thiết kế hiện tại (mock data + benchmark) với `docs/Thể lệ Stage 2.pdf` của ban tổ chức. Dùng làm checklist khi cuộc thi phát dữ liệu thật.

Trạng thái benchmark hiện tại (2026-07-26, `SCHEMA_MODE=bctc` + `AGENT_WORKFLOW_MODE=competition`, `gemini-2.5-flash`, ParadeDB):

| Bộ | N | Weighted | Retrieval F2 | Answer | Execution |
|---|---:|---:|---:|---:|---:|
| Hard | 9 | 1.0000 | 1.0000 | 1.000 | 1.000 |
| Complex | 10 | 1.0000 | 1.0000 | 1.000 | 1.000 |

## 1. Đã khớp với BTC

| Hạng mục | BTC (Thể lệ Stage 2) | Hiện tại |
|---|---|---|
| Output schema | `id, question, answer, relevant_docs, relevant_tables, pandas_query, csv_path` | `pipeline.runner.run_batch` xuất đủ 7 field |
| Công thức F2 | `F2 = 5·P·R / (4·P + R)` | `metrics.retrieval` dùng đúng công thức |
| Trọng số weighted | 0.5 retrieval + 0.25 answer + 0.25 execution | `metrics.weighted` khớp |
| Model doc-per-statement | Mỗi báo cáo là 1 doc riêng (vd. `VNM_01_2023`) | Catalog build 3 doc_id/năm (`VNM_kqkd_2024`, `VNM_cdkt_2024`, `VNM_lctt_2024`), chia sẻ csv_path |
| `relevant_tables` format | `<doc_id>|<position>` (vd. `VNM_01_2023|0`) | Xuất `VNM_kqkd_2024|0` — đúng cú pháp, position hardcode 0 |
| Filter granularity trong agent | Không quy định cụ thể | `verify_coverage_node` lọc theo `doc_id` (không phải csv_path) → drop được từng statement dù share file |

## 2. Khoảng cách cần xử lý khi có dữ liệu thật

### P1 — Bắt buộc trước khi chạy dữ liệu BTC
- **Thêm loại thuyết minh BCTC (TM)**: BTC liệt kê 4 loại báo cáo (CDKT, KQKD, LCTT, thuyết minh BCTC). Mock hiện chỉ có 3. Cần mở rộng `src/rag/catalog/bctc.py` để build doc_id `tm` và ánh xạ description/keywords tương ứng.
- **Xác nhận naming convention doc_id**: BTC dùng số (`VNM_01_2023`), mock dùng chữ (`VNM_kqkd_2024`). Khi có mapping chính thức, cập nhật catalog builder + cột `statement` trong CSV. Nếu 01=CDKT, 02=KQKD, 03=LCTT, 04=TM thì cần bảng dịch đối xứng.
- **Xác nhận format CSV (long vs wide)**: mock dùng long format (`company, year, statement, line_item, value`). Ví dụ `pandas_query` trong Thể lệ có `df['net_revenue']` — gợi ý wide format. Khi nhận file thật, phải kiểm tra shape trước và điều chỉnh:
  - Profiler + prompt (`src/tools/profiler.py`, `prompt.py`)
  - Cách solver generate query
  - Các test snapshot đang giả định long format

### P2 — Nên fix trước khi submit
- **Position trong `relevant_tables`**: hiện hardcode `|0`. Nếu BTC dùng position để chỉ index sheet/tab trong 1 file, cần logic tính position thật.
- **Extend keyword coverage cho TM**: thuyết minh chứa chi tiết tồn kho, khấu hao, thuế… cần bổ sung keyword để retriever không miss.
- **Verify_coverage prompt cần thêm rule TM**: bổ sung quy ước "chi tiết khoản mục, cơ cấu tồn kho, thuế hoãn lại → thuyết minh".

### P3 — Nâng cao ổn định
- **Scale mock**: hiện 5 công ty × 4 năm. BTC dùng 100 × 10. Nên nâng mock lên 20-30 công ty × 5+ năm để đo retrieval khi corpus lớn hơn (recall/precision degrade thế nào).
- **Benchmark thêm câu hỏi TM-centric**: hiện chưa có câu nào bắt buộc dùng thuyết minh.

### P4 — Nice-to-have
- Cross-year, cross-company stress test (câu hỏi > 5 doc_id).
- Test retrieval khi có nhiễu: 2 công ty cùng ticker prefix, năm gần nhau.

## 3. Checklist ngày nhận dữ liệu BTC

1. Kiểm tra 1 file CSV mẫu:
   - Long hay wide? Header có gì? Có cột `statement` không?
   - Naming file (`VNM_01_2023.csv`? `VNM_2023_bctc.csv`?)
   - Số dòng, số cột (đo profiler cost)
2. Dựng bảng mapping `code ↔ report_type` (01/02/03/04 → cdkt/kqkd/lctt/tm) và inject vào `src/rag/catalog/bctc.py`.
3. Chỉnh `RetrievedTable.doc_id` builder để khớp BTC format.
4. Chạy 1 câu hỏi mẫu end-to-end, đọc `runs/*/debug.json` xem retrieval + verify_coverage + solver có in ra đúng doc_id/schema không.
5. Chạy full bộ dev (BTC phát), đo Weighted. Nếu < 0.9, debug theo thứ tự: retrieval F2 → answer accuracy → execution accuracy.
6. Kiểm tra `pandas_query` sinh ra có deterministic (fix seed, không phụ thuộc thời gian) trước khi submit.

## 4. Rủi ro đã biết

- **LLM verify_coverage lệ thuộc description/keywords**: nếu BTC cấp file không kèm metadata phong phú, phải tự sinh (dùng first N rows). Đã có sẵn logic ở catalog builder — cần audit lại khi format thay đổi.
- **Position hardcode |0**: sẽ sai nếu BTC chấm theo vị trí thật.
- **Long-format assumption trong solver prompt**: nếu wide, solver có thể sinh query lỗi hàng loạt.
