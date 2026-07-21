# tabular-analyst-agent

RAG over tabular data (CSV/XLSX) → sinh pandas code → thực thi → trả kết quả số.

Hỗ trợ hai domain (competition / general) và hai chế độ thực thi (fast / agent).

---

## Tổng quan

```
Câu hỏi
  → Retrieve (BM25 + semantic embedding + RRF)
  → Sinh pandas code (LLM hoặc agent loop)
  → Thực thi code trong sandbox
  → Kết quả (float)
```

### Hai domain

| Domain | Mô tả | Retrieval |
|---|---|---|
| `competition` | BCTC Việt Nam — naming convention `{TICKER}_{TYPE}_{YEAR}.csv` | Hard filter (company + year) → BM25 + semantic |
| `general` | Bất kỳ CSV nào — catalog mô tả bằng LLM | Full scan → BM25 + semantic |

### Hai chế độ thực thi

| Mode | Mô tả | Tốc độ |
|---|---|---|
| `fast` | 1 LLM call → code string → execute | Nhanh |
| `agent` | DeepAgents loop (profile → viết code → chạy → sửa lỗi) | Chính xác hơn với câu hỏi phức tạp |
| `hybrid` | Fast trước, fallback sang agent nếu thất bại | Cân bằng |

---

## Kiến trúc

```
src/
  agents/
    chat_agent.py          # Chatbot stateful, stream SSE qua web
    analysis_agent.py      # Agent loop stateless cho pipeline

  modules/
    types.py               # RetrievedTable dataclass (dùng chung)
    retrieval/
      competition/
        parser.py          # ParsedQuery — extract company, year, metric
        catalog.py         # Build catalog từ {TICKER}_{TYPE}_{YEAR}.csv
        retriever.py       # BM25Retriever + HybridRetriever
      general/
        catalog.py         # Build catalog — LLM mô tả từng file
        retriever.py       # GeneralRetriever (BM25 + semantic)
    execution/
      code_generator.py    # Sinh pandas code (1 LLM call)

  pipeline/
    runner.py              # Batch runner: questions → predictions.json

  api/
    server.py              # FastAPI: upload, chat/stream (SSE)

  eval/                    # Chấm điểm retrieval + answer + execution
  tools/                   # Sandbox execution, profiler
  config.py                # Pydantic settings từ .env
```

---

## Yêu cầu

- Python 3.11+
- [`uv`](https://github.com/astral-sh/uv)
- Google AI Studio API key

Docker chỉ cần khi dùng `EXECUTION_BACKEND=docker`.

---

## Cài đặt

```bash
cp .env.example .env
# Điền GOOGLE_API_KEY vào .env

uv sync
```

---

## Chạy web chat

```bash
uv run uvicorn api.server:app --reload --port 8000
```

Mở `http://localhost:8000` → upload CSV → hỏi bằng tiếng Việt.

---

## Batch runner (pipeline)

### Competition mode (BCTC)

```bash
# Bước 1: Build catalog
uv run python -m modules.retrieval.competition.catalog \
  --data-dir mock_data/data \
  --output   mock_data/catalog.json

# Bước 2: Chạy pipeline
uv run python -m pipeline.runner \
  --questions      mock_data/questions_all.json \
  --catalog        mock_data/catalog.json \
  --data-dir       mock_data \
  --output         predictions.json \
  --retriever-mode competition \
  --mode           hybrid
```

### General mode (CSV bất kỳ)

```bash
# Bước 1: Build catalog (LLM mô tả từng file)
uv run python -m modules.retrieval.general.catalog \
  --data-dir mock_data/data \
  --output   mock_data/general_catalog.json

# Bước 2: Chạy pipeline
uv run python -m pipeline.runner \
  --questions      mock_data/questions_all.json \
  --catalog        mock_data/general_catalog.json \
  --data-dir       mock_data \
  --output         predictions_general.json \
  --retriever-mode general \
  --mode           hybrid
```

### Chấm điểm

```bash
uv run python -m eval.run_eval \
  --predictions  predictions.json \
  --ground-truth mock_data/answers_all.json
```

---

## Execution backend

### Local (mặc định)

```env
EXECUTION_BACKEND=local
```

Code sinh ra chạy bằng subprocess trong workspace của session. Không cần Docker. **Chỉ dùng với người dùng tin cậy** — không phải production sandbox.

### Docker

```bash
docker build -f Dockerfile.sandbox -t tabular-analyst-sandbox:latest .
```

```env
EXECUTION_BACKEND=docker
SANDBOX_IMAGE=tabular-analyst-sandbox:latest
```

Docker mode: tắt network, read-only root filesystem, drop capabilities, giới hạn CPU/RAM/PID.

---

## Kết quả đánh giá (mock data)

| Pipeline | Weighted Score | Retrieval F2 | Answer Acc | Execution Acc |
|---|---|---|---|---|
| competition / hybrid | **0.9875** | 0.9750 | 1.0000 | 1.0000 |
| general / hybrid | — | 0.6914* | 1.0000 | 1.0000 |

*Retrieval F2 thấp là artifact của mock catalog nhỏ (5 file, top_k=5 trả toàn bộ). Answer accuracy vẫn 1.0.

---

## Biến môi trường

| Biến | Mặc định | Mô tả |
|---|---|---|
| `GOOGLE_API_KEY` | *(bắt buộc)* | Google AI Studio key |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Model dùng cho LLM calls |
| `EXECUTION_BACKEND` | `local` | `local` hoặc `docker` |
| `SANDBOX_IMAGE` | `data-chat-sandbox:latest` | Docker image cho sandbox |
