# tabular-analyst-agent

Chat với dữ liệu bảng (CSV/XLSX): upload → indexed vào pgvector → hỏi bằng tiếng Việt → LangGraph agent sinh pandas code trong sandbox → trả kết quả số.

Hỗ trợ hai schema mode (`general` / `bctc`) và hai entry point (chat streaming qua FastAPI, batch runner cho pipeline eval).

---

## Tổng quan luồng

```
                    ┌────────────────────────────┐
                    │  Upload CSV / XLSX         │
                    │  → profile + LLM describe  │
                    │  → embed + upsert pgvector │
                    └─────────────┬──────────────┘
                                  │
Câu hỏi ──► intent ──► rewrite ──►│──► retrieval (multi-query + HyDE + RRF)
                                  │
                                  ▼
                               agent ⇄ tools (quick_solve / profile_file / execute_python)
                                  │
                                  ▼
                             self_correct nếu code lỗi
                                  │
                                  ▼
                              answer (float)
```

### Hai schema mode

| Mode | Mô tả | Retrieval |
|---|---|---|
| `general` (default) | Bất kỳ CSV/XLSX nào — catalog mô tả bằng LLM | BM25 + semantic + RRF (batch) / multi-query + HyDE + RRF pgvector (chat) |
| `bctc` | BCTC Việt Nam — naming convention `{TICKER}_{TYPE}_{YEAR}.csv` | Query parser (company + year) → hard filter → BM25 + semantic |

---

## Kiến trúc

```
src/
  agents/
    base/                  # BaseAgent (model + tools + checkpointer)
    tabular_agent/
      agent.py             # TabularAgent — .run() cho batch, .stream() cho chat
      graph.py             # LangGraph: intent → rewrite → retrieval → agent ⇄ tools
      node.py              # node factories (intent, rewrite, retrieval, agent, tools, self_correct)
      state.py             # TabularState + ParsedQuery + _fresh_turn_state
      prompt.py            # general-first prompts + BCTC domain layer
      tools/
        registry.py        # LangChain tool wiring
        profile.py         # profile_file
        search.py          # search_tables
        quick_solve/       # single-shot codegen + sandbox execute + repair

  rag/
    catalog/               # build catalog cho general/bctc
    parser/                # LLM query parser (ParsedQuery)
    retriever/             # bm25 + semantic + hybrid + RRF (rrf_fuse + rrf_merge_by_key)

  db/
    models.py              # CsvCatalog + FileIndexStatus (SQLAlchemy async)
    catalog_store.py       # upsert / search (pgvector cosine) / delete
    index_status_store.py  # per-file indexing state
    engine.py              # AsyncEngine + AsyncSessionLocal

  api/
    server.py              # FastAPI app + AsyncSqliteSaver checkpointer
    deps.py                # make_pgvector_retrieve_fn (multi-query + HyDE + RRF)
    routers/
      ui.py                # static index.html
      sessions.py          # POST /api/session, POST /api/upload/{sid}, GET /api/session/{sid}/files
      chat.py              # POST /api/chat/stream (SSE)
    openai_adapter.py

  pipeline/
    runner.py              # Batch: HybridRetriever pre-retrieve → TabularAgent.run() → predictions.json

  llm/factory.py           # get_chat_model + get_embeddings routing
  tools/
    sandbox.py             # local/docker sandbox + session_dir + stage_workspace_file
    profiler.py            # profile_file (columns + samples + hash cache)
  eval/                    # score_retrieval / score_answer / score_execution / run_eval
  schemas/                 # RetrievedTable + ParsedQuery dataclasses
  config.py                # pydantic settings

alembic/                   # migrations (csv_catalog, file_index_status)
docker-compose.yml         # postgres + pgvector
tests/                     # xem mục Testing
```

---

## Yêu cầu

- Python 3.11+
- [`uv`](https://github.com/astral-sh/uv)
- Google AI Studio API key
- Docker (cho Postgres/pgvector, và sandbox backend nếu chọn `docker`)

---

## Cài đặt

```bash
cp .env.example .env
# Điền GOOGLE_API_KEY vào .env

uv sync

# Khởi động Postgres + pgvector
docker-compose up -d postgres

# Chạy migrations
uv run alembic upgrade head
```

---

## Chạy web chat

```bash
uv run uvicorn api.server:app --reload --port 8000
```

Mở `http://localhost:8000` → upload CSV → hỏi bằng tiếng Việt.

### API endpoints

| Method | Path | Mô tả |
|---|---|---|
| POST | `/api/session` | Tạo session_id mới |
| POST | `/api/upload/{sid}` | Upload CSV/XLSX, trigger index async (profile → LLM describe → embed → pgvector upsert) |
| GET | `/api/session/{sid}/files` | Trạng thái index từng file (`pending` / `ready` / `failed`) |
| POST | `/api/chat/stream` | SSE stream: `token`, `tool_start`, `tool_result`, `error`, `done` |

---

## Batch runner (pipeline)

### Competition mode (BCTC)

```bash
# Bước 1: Build catalog
uv run python -m rag.catalog.bctc \
  --data-dir mock_data/data \
  --output   mock_data/catalog.json

# Bước 2: Chạy pipeline
uv run python -m pipeline.runner \
  --questions      mock_data/questions_all.json \
  --catalog        mock_data/catalog.json \
  --data-dir       mock_data \
  --output         predictions.json \
  --retriever-mode competition
```

### General mode (CSV bất kỳ)

```bash
# Bước 1: Build catalog (LLM mô tả từng file)
uv run python -m rag.catalog.general \
  --data-dir mock_data/data \
  --output   mock_data/general_catalog.json

# Bước 2: Chạy pipeline
uv run python -m pipeline.runner \
  --questions      mock_data/questions_all.json \
  --catalog        mock_data/general_catalog.json \
  --data-dir       mock_data \
  --output         predictions_general.json \
  --retriever-mode general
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

Code sinh ra chạy bằng subprocess trong session workspace. Không cần Docker. **Chỉ dùng với người dùng tin cậy** — không phải production sandbox.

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

## Testing

```
tests/
├── conftest.py            # sys.path bootstrap + shared fixtures (repo_root, catalog_path, mock_data_dir)
├── unit/
│   ├── rag/               # bm25, rrf, catalog_prompt (P0 DESCRIBE brace guard), compact_profile
│   ├── agent/             # state, prompt, routing, graph
│   ├── tools/             # sandbox, quick_solve, profiler_cache
│   ├── llm/               # factory_routing
│   └── db/                # catalog_store, index_status_store (mocks AsyncSessionLocal)
├── integration/           # index_file_flow, retrieve_fn, pipeline_batch, stream_timeout
├── api/                   # test_files_endpoint (TestClient, không cần lifespan/DB)
└── live/                  # env-gated end-to-end (Postgres + LLM + local server)
```

```bash
# Default (không cần Postgres/LLM)
uv run pytest tests -q --ignore=tests/live

# Live e2e (index + retrieve qua pgvector thực)
RUN_LIVE_TESTS=1 uv run pytest tests/live/test_index_e2e.py -q

# Live API endpoints (cần server chạy ở localhost:17823 + test_data/*.csv)
uv run pytest tests/live/test_endpoints_live.py -q
```

---

## Biến môi trường

| Biến | Mặc định | Mô tả |
|---|---|---|
| `GOOGLE_API_KEY` | *(bắt buộc)* | Google AI Studio key |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Model dùng cho LLM calls |
| `EMBEDDING_MODEL` | `bkai-foundation-models/vietnamese-bi-encoder` | Local bi-encoder (768-dim) |
| `EMBEDDING_DEVICE` | `cuda` | `cuda` / `cpu` |
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5440/csvdb` | Postgres + pgvector |
| `SCHEMA_MODE` | `general` | `general` / `bctc` |
| `EXECUTION_BACKEND` | `local` | `local` / `docker` |
| `SANDBOX_IMAGE` | `data-chat-sandbox:latest` | Docker image cho sandbox |
| `AGENT_RUN_TIMEOUT_SECONDS` | `180` | Timeout cho `TabularAgent.run()` |
| `AGENT_STREAM_TIMEOUT_SECONDS` | `180` | Timeout cho `TabularAgent.stream()` |
