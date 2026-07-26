# tabular-analyst-agent

Chat với dữ liệu bảng (CSV/XLSX): upload → indexed vào pgvector → hỏi bằng tiếng Việt → LangGraph agent sinh pandas code trong sandbox → trả kết quả (số, chuỗi, bool).

Hỗ trợ hai schema mode (`general` / `bctc`) và hai entry point (chat streaming qua FastAPI, batch runner cho pipeline eval).

---

## Tổng quan luồng

**Indexing** (async, xảy ra khi upload file):

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'background':'#ffffff','primaryColor':'#ffffff','primaryBorderColor':'#333','lineColor':'#555','fontFamily':'sans-serif'}}}%%
flowchart LR
    UP[/"Upload<br/>CSV / XLSX"/] --> PROF["profile<br/>schema + samples"]
    PROF --> DESC["LLM describe<br/>catalog entry"]
    DESC --> EMB["embed<br/>+ BM25 tokenize"]
    EMB --> DB[("ParadeDB<br/>pgvector + BM25")]

    classDef io fill:#fff8dc,stroke:#b8860b,color:#111
    classDef det fill:#f5f5f5,stroke:#555,color:#111
    classDef llm fill:#e8f0ff,stroke:#3366cc,color:#111
    classDef store fill:#eefbe8,stroke:#3a7d3a,color:#111
    class UP io
    class PROF,EMB det
    class DESC llm
    class DB store
```

**Query** (mỗi lượt hỏi):

```mermaid
%%{init: {'theme':'base', 'themeVariables': {'background':'#ffffff','primaryColor':'#ffffff','primaryBorderColor':'#333','lineColor':'#555','fontFamily':'sans-serif'}}}%%
flowchart TD
    Q[/"Câu hỏi tiếng Việt"/] --> ENTRY{Workflow<br/>mode?}
    ENTRY -->|chat| ORCH["orchestrate<br/>resolve + phân loại action"]
    ENTRY -->|competition| PLANQ["plan_query<br/>rewrite + HyDE + multi-query"]

    ORCH -.->|chitchat<br/>no_data_needed| DIRECT["direct_answer"]
    ORCH -.->|reuse_previous| SOLVE
    ORCH -->|retrieve_new| RETR
    PLANQ --> RETR

    RETR["retrieval<br/>BM25 + vector + RRF"] --> VERIFY["verify_coverage<br/>lọc doc_id thừa"]
    VERIFY -.->|0 file| NOFILES["no_files"]
    VERIFY -->|≥1 file| SOLVE

    SOLVE["solve<br/>profile → REPL loop (run_code) → guard"] --> FORMAT["format_answer"]

    FORMAT --> ANS[/"answer<br/>số / chuỗi / bool"/]
    DIRECT --> ANS
    NOFILES --> ANS

    classDef io fill:#fff8dc,stroke:#b8860b,color:#111
    classDef llm fill:#e8f0ff,stroke:#3366cc,color:#111
    classDef det fill:#f5f5f5,stroke:#555,color:#111
    classDef branch fill:#ffffff,stroke:#333,color:#111
    class Q,ANS io
    class ORCH,PLANQ,VERIFY,SOLVE,FORMAT llm
    class RETR,DIRECT,NOFILES det
    class ENTRY branch

    linkStyle default stroke:#555,stroke-width:1.2px
```

Graph là **deterministic LangGraph, không tool ở top-level**. LLM chỉ nằm trong node cụ thể (`orchestrate`/`plan_query`, `verify_coverage`, `solve`, `format_answer`); trong node `solve`, LLM gọi tool `run_code` iteratively qua REPL loop và tự sửa lỗi qua stdout/traceback (không còn sub-graph riêng). Chi tiết ở `docs/ARCHITECTURE.md` và lộ trình refactor ở `docs/REFACTOR_PLAN.md`.

### Hai schema mode × hai workflow mode

Schema mode (`SCHEMA_MODE`):

| Mode | Mô tả | Prompt domain |
|---|---|---|
| `general` (default) | Bất kỳ CSV/XLSX nào — catalog mô tả bằng LLM | Rule chung |
| `bctc` | BCTC Việt Nam — naming `{TICKER}_{YEAR}_bctc.csv` | Bổ sung rule domain BCTC (bcdk/kqkd/lctt/tm, ROE/ROA…) |

Workflow mode (`AGENT_WORKFLOW_MODE`):

| Mode | Entry node | Đặc điểm |
|---|---|---|
| `chat` (default) | `orchestrate` | Multi-turn, hỗ trợ chitchat / reuse file lượt trước / no_data_needed |
| `competition` | `plan_query` | Single-turn, câu hỏi độc lập, không chitchat — dùng cho batch benchmark |

---

## Kiến trúc

```
src/
  agents/
    base/                  # BaseAgent (model + checkpointer)
    tabular_agent/
      agent.py             # TabularAgent — .run() cho batch, .stream() cho chat
      graph.py             # build_graph: (orchestrate | plan_query) → retrieval → verify_coverage → solve → format_answer
      node.py              # orchestrate, plan_query, direct_answer, retrieval, verify_coverage, solve, format_answer, no_files
      state.py             # TabularState (per-turn scratch + persistent messages)
      schemas.py           # OrchestrationOutput, QueryPlanOutput, VerifyCoverageOutput (structured outputs)
      prompt.py            # ORCHESTRATE_PROMPT, COMPETITION_QUERY_PLAN_PROMPT, VERIFY_COVERAGE_PROMPT, get_repl_system, get_format_answer_system
      utils.py             # compact_messages (last-N turns), get_last_human_content, parse_execute_python_result
      solve/               # solve_node helpers (KHÔNG phải sub-graph — inline trong node.py::solve_node)
        profile.py         # profile_file_core (+ content-hash cache)
        grounding.py       # build_solve_context / format_solve_context (compact schema)
        guards.py          # guard_result — reject None/NaN/Inf/non-zero exit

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
    runner.py              # Batch: HybridRetriever pre-retrieve → TabularAgent.run() → runs/<timestamp>/

  llm/factory.py           # get_chat_model + get_embeddings routing
  tools/
    sandbox.py             # local/docker sandbox + session_dir + stage_workspace_file
    profiler.py            # profile_file (columns + samples + hash cache)
  eval/
    run_eval.py            # scorer: nhận predictions JSON / run folder → scores + debug.json
    score_retrieval.py     # F2 macro (50% competition score)
    score_answer.py        # answer accuracy với tolerance (25%)
    score_execution.py     # chạy pandas_query qua exec() và so với gold (25%)

runs/                      # output của pipeline.runner (gitignored)
  <timestamp>_<mode>_<questions>/
    predictions.json       # raw agent output
    meta.json              # run config (questions, catalog, mode, ...)
    scores.json            # numeric scores (sau khi chạy eval)
    debug.json             # per-question merged view: pred vs gold
    report.txt             # text report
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

# Khởi động ParadeDB (BM25 + pgvector). Sau khi pull PR này, wipe volume cũ trước:
docker compose down -v && docker compose up -d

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
| POST | `/api/chat/stream` | SSE stream: `node_start`, `token`, `error`, `done` (mọi node LangGraph đều emit events) |

---

## Batch runner + Eval

### Luồng chuẩn

```
pipeline.runner  →  runs/<timestamp>/predictions.json + meta.json
eval.run_eval    →  runs/<timestamp>/scores.json + debug.json + report.txt
```

### Competition mode (BCTC)

```bash
# Bước 1: Build catalog
uv run python -m rag.catalog.bctc \
  --data-dir mock_data/data \
  --output   mock_data/catalogs/bctc.json

# Bước 2: Chạy pipeline → tự tạo run folder
uv run python -m pipeline.runner \
  --questions      mock_data/benchmark/all/questions.json \
  --catalog        mock_data/catalogs/bctc.json \
  --data-dir       mock_data \
  --retriever-mode competition

# Bước 3: Chấm điểm (truyền vào folder vừa tạo)
uv run python -m eval.run_eval \
  --predictions  runs/<timestamp>_bctc_questions/ \
  --ground-truth mock_data/benchmark/all/answers.json \
  --data-dir     mock_data
```

### General mode (CSV bất kỳ)

```bash
# Bước 1: Build catalog (LLM mô tả từng file)
uv run python -m rag.catalog.general \
  --data-dir mock_data/data \
  --output   mock_data/general_catalog.json

# Bước 2: Chạy pipeline
uv run python -m pipeline.runner \
  --questions      mock_data/benchmark/all/questions.json \
  --catalog        mock_data/general_catalog.json \
  --data-dir       mock_data \
  --retriever-mode general

# Bước 3: Chấm điểm
uv run python -m eval.run_eval \
  --predictions  runs/<timestamp>_general_questions/ \
  --ground-truth mock_data/benchmark/all/answers.json \
  --data-dir     mock_data
```

### Output mỗi run

| File | Nội dung |
|---|---|
| `predictions.json` | Raw agent output: `id`, `question`, `relevant_docs`, `pandas_query`, `answer` |
| `meta.json` | Config của run: questions, catalog, mode, timestamp |
| `scores.json` | `weighted_score`, `retrieval_f2_macro`, `answer_accuracy`, `execution_accuracy` |
| `debug.json` | Per-question: `pred_answer` vs `gold_answer`, `exec_result`, `exec_error`, `retrieval_f2`, `pred_docs` vs `gold_docs` |
| `report.txt` | Text report in-terminal |

### Tùy chọn khác

```bash
# Chỉ score một file predictions.json có sẵn (không ghi vào folder)
uv run python -m eval.run_eval --predictions predictions.json

# Self-check: dùng ground truth làm predictions (kỳ vọng score = 1.0)
uv run python -m eval.run_eval

# Override output path (legacy — lưu trực tiếp ra file thay vì folder)
uv run python -m pipeline.runner --questions ... --catalog ... --output predictions.json
```

---

## Benchmarks

BCTC benchmark, `SCHEMA_MODE=bctc` + `AGENT_WORKFLOW_MODE=competition`, `gemini-2.5-flash`, ParadeDB retriever. Chạy lại sau khi verify_coverage filter theo doc_id + prompt kèm rule BCTC (2026-07-26):

| Bộ câu hỏi | N | Weighted | Retrieval F2 | Answer | Execution |
|---|---:|---:|---:|---:|---:|
| Hard (`bctc_hard_questions.json`) | 9 | **1.0000** | 1.0000 | 1.000 (9/9) | 1.000 (9/9) |
| Complex (`bctc_complex_questions.json`) | 10 | **1.0000** | 1.0000 | 1.000 (10/10) | 1.000 (10/10) |

Weighted = 0.5·retrieval_F2_macro + 0.25·answer_accuracy + 0.25·execution_accuracy.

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
│   ├── agent/             # state (_fresh_turn_state), prompt, routing (intent/coverage/validate_result), graph (orchestrator + solve sub-graph)
│   ├── tools/             # sandbox, profiler_cache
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
| `EMBEDDING_DEVICE` | `cpu` | `cuda` / `cpu` |
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5440/csvdb` | Postgres + pgvector |
| `SCHEMA_MODE` | `general` | `general` / `bctc` |
| `EXECUTION_BACKEND` | `local` | `local` / `docker` |
| `SANDBOX_IMAGE` | `data-chat-sandbox:latest` | Docker image cho sandbox |
| `AGENT_RUN_TIMEOUT_SECONDS` | `180` | Timeout cho `TabularAgent.run()` |
| `AGENT_STREAM_TIMEOUT_SECONDS` | `180` | Timeout cho `TabularAgent.stream()` |
| `REPL_MAX_STEPS` | `10` | Số bước tối đa của REPL loop trong `solve` node |
| `MAX_ATTEMPTS` | `10` | Cap retry cho execute_python (legacy) |
| `MAX_PROMPT_TURNS` | `3` | Số turn gần nhất giữ lại khi feed vào node orchestrate |
| `MAX_EXECUTE_PYTHON_STDOUT_CHARS` | `4000` | Trần stdout mỗi step REPL trước khi feed lại LLM |
| `AGENT_WORKFLOW_MODE` | `chat` | `chat` (orchestrate + multi-turn) / `competition` (plan_query, single-turn) |
| `LLM_BACKEND` | `gemini` | `gemini` (Google AI Studio) / `vllm` (OpenAI-compatible endpoint) |
| `RETRIEVER_BACKEND` | `paradedb` | `paradedb` (BM25+vector native SQL) / `local` (in-memory, batch only) |
