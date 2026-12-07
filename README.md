# tabular-analyst-agent

Ask a question in plain language over a folder of CSV and Excel files and get the number back, with the calculation behind it. No formulas to write.

- **Finds the right file on its own.** Each uploaded file is summarized and indexed. On the benchmark below it picked the right table for all 19 questions, among 20 files with the same columns.
- **Calculates instead of guessing.** The model does not do the arithmetic: the agent writes pandas code and runs it in a separate process; when the code fails, it reads the error and tries again.
- **Shows its work.** Each answer comes with the code and output behind it. Click a number in a result table to see where it came from; a badge flags numbers the output does not contain.

**Benchmark.** 17 of 19 right (hard 9/9, complex 8/10) on 19 questions I wrote over the public financial statements of five Vietnamese listed companies, run once with Gemini 3.8 Flash on 30 Nov 2026. A small benchmark I wrote myself, so a sanity check rather than a production accuracy figure. Both misses had the right digits; the scorer misread the thousands separators.

Personal project, sole author: agent, retrieval, evaluation, API and UI. I write the specs, tests and evals; AI coding agents do much of the typing. Demo video and screenshots: [phucduocdoan.github.io/work/ai-data-analyst](https://phucduocdoan.github.io/work/ai-data-analyst/).

The technical documentation below is in Vietnamese.

---

Chat với dữ liệu bảng (CSV/XLSX): upload → indexed vào pgvector → hỏi bằng tiếng Việt → LangGraph agent sinh pandas code trong sandbox → trả kết quả (số, chuỗi, bool).

Hỗ trợ hai schema mode (`general` / `bctc`) và hai entry point (chat streaming qua FastAPI, batch runner cho pipeline eval).

---

## Tổng quan luồng

**Indexing** (async, khi upload file):

```mermaid
flowchart LR
    UP[/Upload CSV/XLSX/] --> PROF[profile] --> DESC[LLM describe] --> EMB[embed + BM25] --> DB[(ParadeDB)]
```

**Query** (mỗi lượt hỏi):

```mermaid
flowchart TD
    Q[/Câu hỏi/] --> E{mode?}
    E -->|chat| ORCH[orchestrate]
    E -->|competition| PLAN[plan_query]

    ORCH -.->|chitchat / no_data| DIRECT[direct_answer]
    ORCH -.->|reuse_previous| SOLVE
    ORCH -->|retrieve_new| RETR
    PLAN --> RETR

    RETR[retrieval BM25+vector+RRF] --> VER[verify_coverage]
    VER -.->|0 file| NOFILES[no_files]
    VER --> SOLVE[solve REPL loop]
    SOLVE --> FMT[format_answer] --> ANS[/answer/]
    DIRECT --> ANS
    NOFILES --> ANS
```

Cả `orchestrate` (khi `retrieve_new`) và `plan_query` đều sinh `rewritten_query` + `multi_queries` + `hyde` trước khi vào `retrieval` — khác biệt: `orchestrate` còn phân loại chitchat/reuse/no_data cho multi-turn, `plan_query` luôn plan (single-turn benchmark).

Graph là **deterministic LangGraph, không tool ở top-level**. LLM chỉ nằm trong node cụ thể (`orchestrate`/`plan_query`, `verify_coverage`, `solve`, `format_answer`); trong `solve`, LLM gọi `run_code` iteratively qua REPL loop và tự sửa lỗi qua stdout/traceback. Chi tiết ở `docs/ARCHITECTURE.md`.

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

```env
# --- Bắt buộc ---
GOOGLE_API_KEY=...

# --- Model & embedding ---
GEMINI_MODEL=gemini-2.5-flash
EMBEDDING_MODEL=bkai-foundation-models/vietnamese-bi-encoder   # local bi-encoder, 768-dim
EMBEDDING_DEVICE=cpu                                           # cpu | cuda
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5440/csvdb

# --- Mode ---
SCHEMA_MODE=general              # general | bctc
AGENT_WORKFLOW_MODE=chat         # chat (multi-turn) | competition (single-turn)
LLM_BACKEND=gemini               # gemini | vllm (OpenAI-compatible)
RETRIEVER_BACKEND=paradedb       # paradedb (BM25+vector) | local (in-memory, batch only)

# --- Sandbox ---
EXECUTION_BACKEND=local          # local | docker
SANDBOX_IMAGE=data-chat-sandbox:latest

# --- Timeouts & limits ---
AGENT_RUN_TIMEOUT_SECONDS=180
AGENT_STREAM_TIMEOUT_SECONDS=180
REPL_MAX_STEPS=10                # bước tối đa của REPL loop trong solve node
MAX_ATTEMPTS=10                  # cap retry execute_python (legacy)
MAX_PROMPT_TURNS=3               # số turn gần nhất giữ khi feed vào orchestrate
MAX_EXECUTE_PYTHON_STDOUT_CHARS=4000   # trần stdout mỗi step REPL
```
