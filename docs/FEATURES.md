# Features & Build Order — R2AI Text-to-Pandas BCTC

> **Nguyên tắc:** Không có measurement thì không có improvement.
> Build eval harness trước, sau đó mới build từng component và đo ngay trên mock data.

---

## Cập nhật kiến trúc (2026-07-25)

Bản build order gốc dưới đây (F-00 → F-61) được lập kế hoạch theo pipeline **thẳng** (parser → retriever → generator → executor → self-healing). Sau refactor 2026-07-24, các feature sau đã được hợp nhất vào một compiled LangGraph:

| Feature gốc | Trạng thái hiện tại |
|---|---|
| F-10 Query Parser | ✅ Node `orchestrate` (chat) / `plan_query` (competition) — single structured LLM call gộp intent + rewrite + HyDE + multi-query |
| F-11 BM25 Retriever | ✅ `rag/retriever/bm25.py` (batch) |
| F-30 Embedder | ✅ `rag/catalog` (`build_catalog_entry` + `build_index_text`) + ParadeDB (pgvector + pg_search, chat) |
| F-31 Hybrid Retriever | ✅ `InMemoryHybridRetriever` (BM25 + semantic + RRF) — batch; chat dùng `ParadeDBHybridRetriever` (native BM25 `@@@` + vector cosine, weighted RRF per query + RRF fuse across queries). Dispatch qua `rag/retriever/factory.py::make_retrieve_fn` theo `RETRIEVER_BACKEND` |
| F-21 Code Generator | ✅ REPL loop inline trong node `solve` — LLM gọi tool `run_code` iteratively (không còn sub-graph PandasSolver) |
| F-22 Sandbox Executor | ✅ `tools/sandbox.py` — gọi từ `solve` qua `execute_python_code` |
| F-40 Self-Healing Executor | ✅ REPL loop trong node `solve` — LLM thấy stdout/traceback sau mỗi bước, tự sửa ngay trong lần gọi tiếp theo; tối đa `REPL_MAX_STEPS=10` bước. Không còn `REPAIR_SUFFIX` hay retry graph. |
| F-50 Output Formatter | ✅ Node `format_answer` + batch runner |
| F-51 Batch Runner | ✅ `pipeline/runner.py` |
| F-61 Chatbot UI | ✅ `api/routers/chat.py` SSE + `static/index.html` |

Chi tiết kiến trúc mới xem `docs/ARCHITECTURE.md`; lộ trình refactor ở `docs/REFACTOR_PLAN.md`.

---

## Bối cảnh thời gian

| Mốc | Ngày | Ý nghĩa |
|-----|------|---------|
| Hôm nay | 20/07/2026 | Bắt đầu build |
| Kickoff + có data thật | 01/08/2026 | BTC cung cấp đề bài & BCTC dataset |
| Vòng 1 kết thúc | 31/08/2026 | Nộp bài lần đầu |
| Vòng 2 kết thúc | 10/09/2026 | Nộp bài final |
| Demo day | 11/09/2026 | Pitching sản phẩm |

**Thời gian thực tế:** ~12 ngày pre-data để build infrastructure, ~30 ngày post-data để tune và nộp.

---

## Phân bổ điểm & tác động

```
Table Retrieval   ████████████████████████████████████████████████████ 50%
Answer Accuracy   ████████████████████████████ 25%
Exec Accuracy     ████████████████████████████ 25%
```

---

## Build Order

### SPRINT 0 — Foundation (20/07 → 25/07) — *Trước khi có data thật*

> **Mục tiêu:** Có vòng lặp đo được. Khi data thật đến là plug in ngay, không cần refactor.

---

#### F-00 · Eval Harness ⭐ Build đầu tiên

**Tại sao trước?** Không có eval thì mọi thứ build ra đều không biết tốt hay không.

**Gồm 3 scorer:**

```python
# eval/score_retrieval.py
def f2_score(pred_tables: list[str], gold_tables: list[str]) -> float:
    """F2 macro — recall quan trọng hơn precision (beta=2)."""

# eval/score_answer.py
def answer_accuracy(pred: float, gold: float, tolerance: float) -> bool:
    """Khớp trong ngưỡng sai số BTC công bố."""

# eval/score_execution.py
def execution_accuracy(pandas_code: str, csv_paths: list[str], gold: float) -> bool:
    """Chạy code, so kết quả với gold."""
```

**Input:** `questions.json` + `answers_groundtruth.json` (mock)
**Output:** `{f2: 0.xx, answer_acc: 0.xx, exec_acc: 0.xx}`

**Verify:** Chạy được trên 5 câu mock, in ra 3 số điểm.

---

#### F-01 · Catalog Builder

**Gồm:**
- Đọc tất cả CSV trong `data/`, build `catalog.json` tự động
- Extract: company, year, report_type, columns, sample rows (5 dòng), keywords
- Hỗ trợ cả mock data lẫn data thật (chỉ cần đặt CSV đúng naming convention)

```python
# preprocessing/build_catalog.py
def build_catalog(data_dir: str) -> list[dict]:
    """Scan data/, trả về list metadata cho mỗi CSV."""
```

**Verify:** `catalog.json` có đủ 5 entries từ mock data, mỗi entry có `keywords` không rỗng.

---

### SPRINT 1 — Retrieval Baseline (25/07 → 01/08)

> **Mục tiêu:** Có retriever chạy được trên mock, đo F2 > 0.6 trước khi Kickoff.

---

#### F-10 · Query Parser

Trích xuất structured signals từ câu hỏi tiếng Việt:

```python
# pipeline/query_parser.py
@dataclass
class ParsedQuery:
    companies: list[str]     # ["VNM", "HPG"]
    years: list[int]         # [2024, 2023]
    report_types: list[str]  # ["kqkd", "bcdk"]  ← inferred từ metric
    metric_keywords: list[str]  # ["doanh thu thuần", "lợi nhuận gộp"]
    is_comparison: bool      # True nếu so sánh ≥2 công ty/năm
    is_derived: bool         # True nếu cần tính ROE, ROA, D/E...
```

**Financial keyword → report_type mapping:**

| Từ khoá | Report type |
|---------|-------------|
| doanh thu, lợi nhuận, giá vốn, EPS, lãi cổ phiếu | `kqkd` |
| tổng tài sản, nợ phải trả, vốn chủ sở hữu, hàng tồn kho | `bcdk` |
| lưu chuyển tiền, tiền thuần | `lctt` |
| ROE, ROA, D/E ratio *(tính từ nhiều bảng)* | `bcdk` + `kqkd` |
| tăng trưởng YoY | cùng loại báo cáo, dùng cột `nam_truoc` |

**Verify:** 5 câu mock parse đúng company + year + report_type.

---

#### F-11 · BM25 Retriever ⭐ Chiếm 50% điểm

Retriever đơn giản nhất, nhanh nhất để có baseline F2 score:

```python
# pipeline/retriever.py
class BM25Retriever:
    def retrieve(self, query: ParsedQuery, top_k: int = 5) -> list[RetrievedTable]:
        # 1. Hard filter: company + year (exact match từ ParsedQuery)
        # 2. BM25 score trên: keywords catalog + chi_tieu sample
        # 3. Trả về top_k kèm score
```

**Strategy:**
- Hard filter trước (company, year) → giảm từ ~4000 xuống ~4 bảng/query
- BM25 score trên `keywords` field trong catalog
- Nếu `is_derived=True` → tự động thêm cả `bcdk` lẫn `kqkd`
- Nếu `is_comparison=True` → retrieve cho từng company riêng

**Verify:** F2 score trên 5 câu mock ≥ 0.70.

---

### SPRINT 2 — Code Generation (01/08 → 10/08) — *Sau Kickoff, có data thật*

> **Mục tiêu:** Sinh pandas code chạy được cho tất cả 5 câu mock. Exec accuracy = 100% trên mock.

---

#### F-20 · Preprocessing Pipeline (cho data thật)

Khi BTC cung cấp file BCTC gốc (PDF/Excel), cần:

```
preprocessing/
├── extract_tables.py     # PDF/Excel → raw CSV (dùng pdfplumber / openpyxl)
├── normalize_schema.py   # Chuẩn hoá về 5 cột: chi_tieu, ma_so, thuyet_minh, nam_nay, nam_truoc
└── build_catalog.py      # Tạo catalog.json + detect header offset (tái dùng profile_file)
```

**Quy tắc chuẩn hoá:**
- Loại bỏ dòng trống, dòng chỉ có số thứ tự
- Detect và loại subtotal rows (dòng "Tổng cộng", "Cộng")
- Đơn vị: chuẩn hoá về VNĐ (nếu báo cáo dùng triệu VNĐ thì × 1.000.000)

**Verify:** 1 file BCTC mẫu → CSV chuẩn 5 cột, catalog entry hợp lệ.

---

#### F-21 · Pandas Code Generator

```python
# pipeline/code_generator.py
class PandasCodeGenerator:
    def generate(self, question: str, tables: list[RetrievedTable]) -> str:
        # Build prompt: question + schema + sample rows
        # Gọi LLM (Gemini)
        # Extract code block từ response
        # Return pandas code string
```

**Prompt structure:**

```
NHIỆM VỤ: Sinh pandas code để trả lời câu hỏi tài chính.

CÂU HỎI: {question}

DỮ LIỆU:
{for each table:}
  File: {csv_path}
  Loại: {report_type_vi} — {company_name} năm {year}
  Cột: chi_tieu | ma_so | nam_nay (VNĐ) | nam_truoc (VNĐ)
  Mẫu 3 dòng:
  {sample_rows}

QUY TẮC CODE:
- Kết quả cuối là 1 giá trị float, in ra stdout
- Dùng str.contains() để tìm dòng, không hardcode index
- Đường dẫn tương đối: pd.read_csv('data/VNM_kqkd_2024.csv')
- Xử lý NaN: .fillna(0) hoặc dropna() trước khi tính

CHỈ TRẢ VỀ CODE, không giải thích.
```

**Verify:** 5 câu mock → 5 code đúng syntax, chạy được trong sandbox.

---

#### F-22 · Sandbox Executor

```python
# pipeline/executor.py
class PandasExecutor:
    def execute(self, code: str, data_dir: str) -> tuple[float | None, str]:
        # Chạy code trong subprocess (timeout 30s)
        # Capture stdout → parse float
        # Return (result, error_message)
```

**Tái dụng:** `execute_python` từ `app/sandbox.py` — chỉ wrap thêm float parsing.

**Verify:** Chạy code mẫu từ `answers_groundtruth.json`, kết quả khớp gold.

---

### SPRINT 3 — Semantic Retrieval (10/08 → 20/08)

> **Mục tiêu:** Nâng F2 từ BM25 baseline lên ≥ 0.85 bằng hybrid retrieval.

---

#### F-30 · Schema Embedder

```python
# pipeline/embedder.py
def embed_catalog(catalog: list[dict]) -> None:
    """
    Embed mỗi entry trong catalog:
    text = f"{company_name} {year} {report_type_vi} {' '.join(keywords)}"
    Lưu embeddings vào catalog_vectors.npy
    """
```

**Model:** `text-embedding-004` (Google) hoặc `intfloat/multilingual-e5-small` (local, free)

**Verify:** Embed 5 mock entries, cosine similarity câu hỏi số 1 với VNM_kqkd_2024 > 0.8.

---

#### F-31 · Hybrid Retriever

```python
# pipeline/retriever.py
class HybridRetriever:
    def retrieve(self, query: ParsedQuery, top_k: int = 5) -> list[RetrievedTable]:
        # 1. Hard filter (company + year) — giống BM25Retriever
        # 2. BM25 score
        # 3. Semantic score (cosine similarity)
        # 4. final_score = 0.4 * bm25 + 0.6 * semantic
        # 5. Threshold: score > 0.5 → relevant (ưu tiên recall)
```

**Tuning:** Thay đổi threshold trên mock để tối ưu F2 (nhớ F2 ưu tiên recall).

**Verify:** F2 trên mock ≥ 0.85, cải thiện so với BM25 thuần.

---

### SPRINT 4 — Self-Healing & Multi-table (20/08 → 28/08)

> **Mục tiêu:** Tăng Execution Accuracy với retry loop và xử lý case phức tạp.

---

#### F-40 · Self-Healing Executor ✅ Done (REPL loop)

LLM gọi tool `run_code` iteratively **inline trong node `solve`** (không còn sub-graph). Sau mỗi bước, LLM thấy stdout + stderr qua ToolMessage và tự sửa trong lần gọi tiếp theo — không cần `REPAIR_SUFFIX` hay retry graph.

```
REPL_MAX_STEPS = 10  # config.repl_max_steps
tool_choice = "any"  # Gemini  |  "required" cho vLLM
```

Sơ đồ vòng lặp:
```
for _ in range(max_steps):
    response = await bound.ainvoke(messages)          # LLM sinh code
    code = response.tool_calls[0]["args"]["code"]
    raw = await execute_python_code(session_id, code) # sandbox chạy code
    # append ToolMessage(stdout + result_line + stderr_line)
    if has_result: break                               # thoát sớm khi có kết quả
```

**Verify:** Test với câu có lỗi NameError lần đầu — LLM sửa được ở bước tiếp theo (`tests/unit/agent/solve/`).

---

#### F-41 · Derived Metric Handler

Các chỉ số dẫn xuất cần tính từ nhiều bảng:

```python
# pipeline/derived_metrics.py
DERIVED_METRICS = {
    "ROE": "loi_nhuan_sau_thue / von_chu_so_huu",        # kqkd + bcdk
    "ROA": "loi_nhuan_sau_thue / tong_tai_san",           # kqkd + bcdk
    "D/E": "no_phai_tra / von_chu_so_huu",                # bcdk
    "bien_loi_nhuan_gop": "loi_nhuan_gop / doanh_thu_thuan",  # kqkd
    "tang_truong_doanh_thu": "(nam_nay - nam_truoc) / nam_truoc",  # kqkd, 1 bảng
}
```

Khi detect derived metric trong câu hỏi → inject công thức vào prompt.

**Verify:** Câu mock số 4 (D/E ratio HPG) ra đúng 1.029.

---

### SPRINT 5 — Submission Pipeline (28/08 → 31/08)

> **Mục tiêu:** Có file nộp bài hợp lệ trước deadline Vòng 1.

---

#### F-50 · Output Formatter

```python
# pipeline/formatter.py
def format_output(
    id: int,
    question: str,
    answer: float,
    tables: list[RetrievedTable],
    pandas_code: str,
) -> dict:
    return {
        "id": id,
        "question": question,
        "answer": answer,
        "relevant_docs": [t.doc_id for t in tables],
        "relevant_tables": [f"{t.doc_id}|{t.page}" for t in tables],
        "pandas_query": pandas_code,
        "csv_path": ",".join(t.csv_path for t in tables),
    }
```

---

#### F-51 · Batch Submission Runner

```python
# submit/generate_submission.py
"""
Usage: python generate_submission.py --questions questions.json --output submission.json
"""
async def run_batch(questions: list[dict]) -> list[dict]:
    results = []
    for q in tqdm(questions):
        parsed = parser.parse(q["question"])
        tables = retriever.retrieve(parsed)
        code = generator.generate(q["question"], tables)
        answer = executor.execute_with_retry(code, q["question"], tables)
        results.append(formatter.format_output(q["id"], q["question"], answer, tables, code))
    return results
```

**Verify:** Chạy trên 5 câu mock, output JSON hợp lệ theo format BTC, điểm mock ≥ 80%.

---

### SPRINT 6 — Polish (01/09 → 10/09, Vòng 2)

> **Mục tiêu:** Tối ưu điểm số và chuẩn bị Demo day.

---

#### F-60 · Error Analysis Dashboard

Script phân tích câu hỏi nào sai và tại sao:

```
python eval/analyze_errors.py --pred submission.json --gold answers.json

Output:
  ❌ Q3: Retrieval sai — trả về kqkd thay vì bcdk (từ khoá "tổng tài sản" không được map)
  ❌ Q7: Exec error — KeyError 'nam_nay' (tên cột bị chuẩn hoá khác)
  ✅ Q1, Q2, Q4, Q5: đúng
```

---

#### F-61 · Chatbot UI (Demo day)

Tái dụng app hiện tại (`app/`) + wire vào pipeline mới:

- Upload câu hỏi JSON batch → chạy pipeline → hiển thị kết quả
- Hoặc: chat interface hỏi từng câu, trả về answer + citation + pandas code

**Không cần build từ đầu** — `app/main.py` và `app/static/index.html` dùng được, chỉ cần thêm endpoint `/api/bctc/query`.

---

## Tóm tắt theo tuần

```
Tuần 1 (20/07–27/07)  F-00 Eval Harness · F-01 Catalog Builder · F-10 Query Parser
Tuần 2 (27/07–03/08)  F-11 BM25 Retriever · F-20 Preprocessing (sẵn sàng cho data thật)
Tuần 3 (03/08–10/08)  F-21 Code Generator · F-22 Executor  ← có data thật từ 01/08
Tuần 4 (10/08–17/08)  F-30 Embedder · F-31 Hybrid Retriever
Tuần 5 (17/08–24/08)  F-40 Self-Healing · F-41 Derived Metrics
Tuần 6 (24/08–31/08)  F-50 Formatter · F-51 Batch Runner · Nộp Vòng 1
Tuần 7 (01/09–10/09)  F-60 Error Analysis · F-61 UI Polish · Nộp Vòng 2
```

---

## Dependency graph

```mermaid
graph TD
    F00[F-00 Eval Harness] --> F11
    F01[F-01 Catalog Builder] --> F11
    F10[F-10 Query Parser] --> F11

    F11[F-11 BM25 Retriever] --> F31
    F11 --> F21

    F20[F-20 Preprocessing] --> F21
    F21[F-21 Code Generator] --> F22
    F22[F-22 Executor] --> F40
    F22 --> F50

    F30[F-30 Embedder] --> F31
    F31[F-31 Hybrid Retriever] --> F50

    F40[F-40 Self-Healing] --> F51
    F41[F-41 Derived Metrics] --> F51
    F50[F-50 Formatter] --> F51
    F51[F-51 Batch Runner] --> F60

    F60[F-60 Error Analysis] --> F61
    F61[F-61 Chatbot UI]
```

---

## Definition of Done cho mỗi feature

| Feature | Done khi |
|---------|----------|
| F-00 | `pytest eval/` pass, in ra 3 số điểm trên mock |
| F-01 | `catalog.json` tự sinh từ `data/`, có đủ fields |
| F-10 | 5/5 câu mock parse đúng company + year + report_type |
| F-11 | F2 mock ≥ 0.70 |
| F-20 | 1 file BCTC thật → CSV chuẩn 5 cột |
| F-21 | 5/5 câu mock → code đúng syntax, không hallucinate tên cột |
| F-22 | Exec accuracy mock = 100% |
| F-30 | Embed 5 entries, similarity check pass |
| F-31 | F2 mock ≥ 0.85 |
| F-40 | 2/2 câu lỗi cố tình → tự sửa được sau retry |
| F-41 | ROE/ROA/D-E 3 câu test → đúng |
| F-50 | Output JSON valid theo schema BTC |
| F-51 | Batch 5 câu mock → submission.json, score ≥ 80% |
| F-60 | Script in được error breakdown per question |
| F-61 | Demo được live trên localhost |
