# Kiến trúc hệ thống: Text-to-Pandas BCTC (R2AI Stage 2)

## Tổng quan bài toán

Cho một câu hỏi tài chính tiếng Việt và kho dữ liệu ~4.000 bảng BCTC (100 công ty × 10 năm × 4 loại báo cáo), hệ thống phải:

1. **Tìm đúng bảng** chứa dữ liệu liên quan (Table Retrieval — 50% điểm)
2. **Sinh pandas code** tính ra con số đúng (Text-to-Pandas — 25% điểm)
3. **Trả về kết quả** theo format JSON chuẩn (Answer Accuracy — 25% điểm)

---

## 1. Sơ đồ pipeline tổng thể

```mermaid
flowchart TD
    Q["📥 Input\n{id, question}"]

    subgraph PREP["Phase 0 — Offline Preprocessing (chạy 1 lần)"]
        P1["Trích xuất bảng\ntừ file BCTC gốc"]
        P2["Chuẩn hoá schema\n(tên cột, đơn vị, mã số)"]
        P3["Xây dựng Catalog\ncatalog.json"]
        P4["Embed schema + keywords\n→ Vector Index (FAISS/Chroma)"]
        P1 --> P2 --> P3 --> P4
    end

    subgraph ONLINE["Phase 1 — Table Retrieval (50% điểm)"]
        R1["Query Parsing\ntrích company / year / loại chỉ số"]
        R2["BM25 Filter\nlọc nhanh theo keyword"]
        R3["Semantic Rerank\nembedding similarity"]
        R4["Relevant Tables\n[doc_id, csv_path, schema]"]
        R1 --> R2 --> R3 --> R4
    end

    subgraph GEN["Phase 2 — Text-to-Pandas (25% điểm)"]
        G1["Context Builder\nghép schema + câu hỏi"]
        G2["LLM Code Gen\n(Gemini / GPT-4o)"]
        G3["Pandas Code\nchạy được"]
        G1 --> G2 --> G3
    end

    subgraph EXEC["Phase 3 — Execution & Output (25% điểm)"]
        E1["Sandbox Executor\nchạy pandas code"]
        E2["Answer Validator\nkiểm tra float hợp lệ"]
        E3["Output Formatter\nJSON chuẩn cuộc thi"]
        E1 --> E2 --> E3
    end

    Q --> PREP
    Q --> ONLINE
    PREP --> ONLINE
    R4 --> GEN
    Q --> GEN
    GEN --> EXEC
    R4 --> E3

    E3 --> OUT["📤 Output JSON\n{answer, relevant_docs,\nrelevant_tables, pandas_query, csv_path}"]
```

---

## 2. Cấu trúc dữ liệu

### 2.1 Naming convention cho CSV

```
data/
├── {COMPANY}_{TYPE}_{YEAR}.csv
│
├── VNM_bcdk_2024.csv      # Bảng cân đối kế toán
├── VNM_kqkd_2024.csv      # Báo cáo KQKD
├── VNM_lctt_2024.csv      # Lưu chuyển tiền tệ
├── VNM_tm_2024.csv        # Thuyết minh
├── HPG_bcdk_2024.csv
└── ...
```

**TYPE mapping:**
| Code | Loại báo cáo |
|------|-------------|
| `bcdk` | Bảng cân đối kế toán |
| `kqkd` | Báo cáo kết quả kinh doanh |
| `lctt` | Báo cáo lưu chuyển tiền tệ |
| `tm`   | Thuyết minh BCTC |

### 2.2 Schema chuẩn cho mỗi CSV

```csv
chi_tieu,ma_so,thuyet_minh,nam_nay,nam_truoc
Doanh thu thuần...,10,,62535000000000,58990000000000
```

| Cột | Mô tả |
|-----|-------|
| `chi_tieu` | Tên chỉ tiêu (tiếng Việt) |
| `ma_so` | Mã số dòng trong báo cáo gốc |
| `thuyet_minh` | Số thuyết minh tham chiếu |
| `nam_nay` | Giá trị năm hiện tại (VNĐ) |
| `nam_truoc` | Giá trị năm trước (để so sánh YoY) |

### 2.3 Catalog (catalog.json)

```json
{
  "doc_id": "VNM_kqkd_2024",
  "company": "VNM",
  "company_name": "Công ty CP Sữa Việt Nam",
  "year": 2024,
  "report_type": "income_statement",
  "report_type_vi": "Báo cáo kết quả kinh doanh",
  "csv_path": "data/VNM_kqkd_2024.csv",
  "page": 45,
  "columns": ["chi_tieu", "ma_so", "thuyet_minh", "nam_nay", "nam_truoc"],
  "keywords": ["doanh thu", "lợi nhuận", "giá vốn", "chi phí", "thuế"]
}
```

---

## 3. Table Retrieval — chi tiết

Đây là bài toán khó nhất (50% điểm). Cần kết hợp nhiều tín hiệu:

```mermaid
flowchart LR
    Q["Câu hỏi:\n'Doanh thu thuần VNM 2024?'"]

    subgraph PARSE["Step 1: Query Parsing"]
        QP1["Company: VNM"]
        QP2["Year: 2024"]
        QP3["Metric: doanh thu thuần\n→ loại báo cáo: kqkd"]
    end

    subgraph FILTER["Step 2: Hard Filter"]
        F1["Lọc catalog theo\ncompany=VNM, year=2024"]
        F2["Còn lại: 4 bảng\n(bcdk, kqkd, lctt, tm)"]
        F1 --> F2
    end

    subgraph RANK["Step 3: Ranking"]
        BM["BM25 score\ntrên keywords + chi_tieu"]
        SEM["Semantic score\nembedding question vs schema"]
        COMBO["Weighted sum\n0.4×BM25 + 0.6×Semantic"]
        BM --> COMBO
        SEM --> COMBO
    end

    subgraph OUT["Output"]
        T1["✅ VNM_kqkd_2024 (score: 0.92)"]
        T2["VNM_bcdk_2024 (score: 0.21)"]
        T3["Threshold = 0.5\n→ chỉ trả về kqkd"]
    end

    Q --> PARSE --> FILTER --> RANK --> OUT
```

### Tín hiệu mapping (financial keyword → report type)

| Từ khoá trong câu hỏi | Report type ưu tiên |
|----------------------|---------------------|
| doanh thu, lợi nhuận, giá vốn, EPS | `kqkd` |
| tổng tài sản, nợ phải trả, vốn chủ sở hữu, D/E | `bcdk` |
| lưu chuyển tiền, tiền thuần, hoạt động đầu tư | `lctt` |
| ROE, ROA (tính từ nhiều bảng) | `bcdk` + `kqkd` |
| tăng trưởng doanh thu YoY | `kqkd` (dùng cột `nam_truoc`) |

---

## 4. Text-to-Pandas — chi tiết

```mermaid
sequenceDiagram
    participant Q as Question
    participant CB as Context Builder
    participant LLM as LLM (Gemini)
    participant EX as Executor
    participant V as Validator

    Q->>CB: câu hỏi + relevant tables
    CB->>CB: load schema từng table<br/>(chi_tieu mẫu, cột, đơn vị)
    CB->>LLM: prompt = question + schemas + examples
    LLM->>EX: pandas code (string)
    EX->>EX: chạy trong sandbox
    EX-->>V: result (float hoặc error)
    V-->>LLM: nếu error → retry với error message
    V->>Q: answer float + pandas_query
```

### Prompt template cho LLM

```
Bạn là chuyên gia phân tích tài chính. Sinh pandas code để trả lời câu hỏi.

CÂU HỎI: {question}

DỮ LIỆU CÓ SẴN:
File: data/VNM_kqkd_2024.csv
Schema:
  chi_tieu    : tên chỉ tiêu (string)
  nam_nay     : giá trị năm 2024 (float, đơn vị VNĐ)
  nam_truoc   : giá trị năm 2023 (float, đơn vị VNĐ)

Mẫu dữ liệu (5 dòng đầu):
{sample_rows}

YÊU CẦU:
- Chỉ dùng pandas, không import thư viện ngoài
- Kết quả cuối là 1 giá trị float (đơn vị VNĐ)
- Dùng str.contains() để tìm dòng, tránh hardcode index
- Code phải chạy được không cần sửa
```

---

## 5. Luồng xử lý câu hỏi multi-table

Câu hỏi so sánh nhiều công ty/năm cần join từ nhiều CSV:

```mermaid
flowchart TD
    Q["'So sánh lợi nhuận gộp\nVNM vs HPG năm 2024'"]

    R["Retrieval\n→ [VNM_kqkd_2024, HPG_kqkd_2024]"]

    subgraph CODE["Generated Code"]
        C1["df_vnm = pd.read_csv('data/VNM_kqkd_2024.csv')"]
        C2["df_hpg = pd.read_csv('data/HPG_kqkd_2024.csv')"]
        C3["vnm_lg = df_vnm[...]['nam_nay'].values[0]"]
        C4["hpg_lg = df_hpg[...]['nam_nay'].values[0]"]
        C5["result = abs(hpg_lg - vnm_lg)"]
        C1 --> C3
        C2 --> C4
        C3 & C4 --> C5
    end

    OUT["{answer: 8865000000000.0,\nrelevant_docs: ['VNM_kqkd_2024', 'HPG_kqkd_2024'],\ncsv_path: 'data/VNM_kqkd_2024.csv,data/HPG_kqkd_2024.csv'}"]

    Q --> R --> CODE --> OUT
```

---

## 6. Cấu trúc thư mục project

```
r2ai-text-to-pandas/
├── data/                          # CSV chuẩn hoá (từ BTC cung cấp)
│   ├── VNM_bcdk_2024.csv
│   ├── VNM_kqkd_2024.csv
│   └── ...
│
├── mock_data/                     # Dữ liệu mock để dev/test
│   ├── data/                      # CSV mock
│   ├── catalog.json               # Index tất cả bảng
│   ├── questions.json             # Mock test set
│   └── answers_groundtruth.json   # Đáp án mock
│
├── pipeline/
│   ├── retriever.py               # Table Retrieval (BM25 + semantic)
│   ├── code_generator.py          # LLM → pandas code
│   ├── executor.py                # Chạy code trong sandbox
│   └── formatter.py              # Tạo JSON output chuẩn cuộc thi
│
├── preprocessing/
│   ├── extract_tables.py          # Trích bảng từ file BCTC gốc
│   ├── normalize_schema.py        # Chuẩn hoá tên cột, đơn vị
│   └── build_catalog.py          # Tạo catalog.json + vector index
│
├── eval/
│   ├── score_retrieval.py         # Tính F2 macro (Table Retrieval)
│   ├── score_answer.py            # Tính Answer Accuracy
│   └── score_execution.py        # Tính Execution Accuracy
│
└── submit/
    └── generate_submission.py     # Chạy full pipeline → file nộp bài
```

---

## 7. Tiêu chí đánh giá và chiến lược tối ưu

```mermaid
pie title Phân bổ điểm cuộc thi
    "Table Retrieval (F2)" : 50
    "Answer Accuracy" : 25
    "Execution Accuracy" : 25
```

### Ưu tiên theo điểm

| Ưu tiên | Component | Tác động | Độ khó |
|---------|-----------|----------|--------|
| 🔴 P0 | Table Retrieval | 50% điểm | Cao |
| 🟡 P1 | Schema chuẩn hoá tốt | Ảnh hưởng cả 3 phần | Trung bình |
| 🟡 P1 | Pandas code generation | 25% điểm | Trung bình |
| 🟢 P2 | Self-healing (retry khi code lỗi) | +5-10% exec accuracy | Thấp |
| 🟢 P2 | Citation chính xác | Điểm thưởng | Thấp |

### Chiến lược Table Retrieval (tối ưu F2)

F2 score ưu tiên **Recall hơn Precision** (không bỏ sót bảng quan trọng):

- Threshold thấp hơn → recall cao hơn → F2 tốt hơn
- Tốt hơn nên trả thêm 1 bảng thừa còn hơn bỏ sót 1 bảng đúng
- Với câu hỏi có chỉ số dẫn xuất (ROE, ROA, tăng trưởng): luôn trả về cả `bcdk` + `kqkd`

---

## 8. Roadmap

```mermaid
gantt
    title Roadmap xây dựng hệ thống
    dateFormat  YYYY-MM-DD
    section Phase 0 - Mock & Foundation
        Mock data + catalog           :done, p0a, 2026-07-20, 3d
        Schema chuẩn hoá              :p0b, after p0a, 3d
        Eval harness (score functions) :p0c, after p0a, 2d
    section Phase 1 - Retrieval
        BM25 baseline retriever        :p1a, after p0b, 3d
        Semantic retriever (embeddings):p1b, after p1a, 4d
        Hybrid + tuning threshold      :p1c, after p1b, 3d
    section Phase 2 - Code Gen
        Prompt engineering             :p2a, after p0c, 4d
        Self-healing executor          :p2b, after p2a, 3d
        Multi-table join patterns      :p2c, after p2b, 2d
    section Phase 3 - Integration
        End-to-end pipeline            :p3a, after p1c, 3d
        Submission generator           :p3b, after p3a, 2d
        Final eval trên mock test      :p3c, after p3b, 2d
```

---

## 9. Rủi ro & Mitigation

| Rủi ro | Khả năng | Mitigation |
|--------|----------|------------|
| Schema bảng BCTC khác nhau giữa các công ty | Cao | Chuẩn hoá về schema 5 cột cố định; dùng `chi_tieu` string matching thay vì index |
| LLM hallucinate tên cột | Trung bình | Luôn inject schema thực vào prompt; validate column names trước khi exec |
| Câu hỏi ROE/ROA cần tính từ 2 bảng | Cao | Retriever phải biết trả về cả `bcdk` + `kqkd` khi detect derived metric |
| Data thật có header lệch / dòng tổng giả | Cao | Tái dùng `profile_file` từ app hiện tại |
| Số lần nộp bài bị giới hạn mỗi ngày | Trung bình | Test kỹ trên mock trước khi nộp thật |
