# Kiến trúc hệ thống — tabular-analyst-agent

> Chat/batch RAG trên dữ liệu bảng (CSV/XLSX). Chat qua FastAPI SSE với ParadeDB session-scoped (BM25 + vector native trong Postgres); batch qua CLI với `InMemoryHybridRetriever` + `catalog.json`. Cùng chia sẻ một compiled LangGraph.

---

## 1. Tổng quan hai entry point

```mermaid
flowchart LR
    subgraph CHAT["Chat (FastAPI SSE)"]
        U["User upload CSV/XLSX<br/>+ câu hỏi"]
        UP["POST /api/upload/{sid}<br/>→ profile + LLM describe<br/>→ embed + upsert pgvector"]
        ST["GET /api/session/{sid}/files<br/>pending / ready / failed"]
        CH["POST /api/chat/stream<br/>SSE: token / tool_start / tool_result / error / done"]
        U --> UP --> ST
        U --> CH
    end

    subgraph BATCH["Batch (pipeline.runner)"]
        Q["questions.json"]
        CAT["catalog.json<br/>(prebuilt)"]
        R["InMemoryHybridRetriever.retrieve<br/>(BM25 + semantic + RRF)"]
        AGENT["TabularAgent.run(<br/>question, tables, data_dir)"]
        OUT["predictions.json<br/>{id, answer, relevant_docs,<br/>relevant_tables, csv_path, pandas_query}"]
        Q --> R
        CAT --> R
        R --> AGENT --> OUT
    end

    subgraph GRAPH["Shared LangGraph (TabularAgent) — deterministic orchestrator + PandasSolver sub-graph"]
        G["intent → (chitchat | rewrite → retrieval → verify_coverage → solve → format_answer)"]
    end

    CH --> GRAPH
    AGENT --> GRAPH
```

Điểm chung: cả hai đều compile cùng một graph. Khác biệt duy nhất ở khâu retrieval — chat inject `retrieve_fn` gọi ParadeDB (BM25 + vector hybrid trong Postgres), batch pre-seed `retrieved_files` từ `InMemoryHybridRetriever` và bỏ qua node retrieval.

---

## 2. LangGraph — `agents/tabular_agent/graph.py`

Orchestrator là **deterministic** graph, **không có tool**. Mọi LLM call nằm trong node cụ thể (`intent`, `rewrite`, `codegen`, `format_answer`, `chitchat`). Sub-graph `PandasSolver` được invoke qua `ainvoke` từ node `solve`.

### Orchestrator flow

```mermaid
flowchart TD
    START([START]) --> INTENT[intent]

    INTENT -->|analysis| REWRITE[rewrite]
    INTENT -->|chitchat| CHITCHAT[chitchat]

    REWRITE --> RETRIEVE[retrieval]
    RETRIEVE --> VERIFY[verify_coverage]

    VERIFY -->|có file| SOLVE[solve<br/>invoke PandasSolver]
    VERIFY -->|rỗng| NOFILES[no_files]

    SOLVE --> FORMAT[format_answer]

    FORMAT --> END1([END])
    NOFILES --> END2([END])
    CHITCHAT --> END3([END])
```

### PandasSolver sub-graph — `agents/tabular_agent/pandas_solver/graph.py`

```mermaid
flowchart TD
    SSTART([START]) --> PROF[profile_and_ground]
    PROF --> CODE[codegen]
    CODE --> VC[validate_code]
    VC --> EXEC[execute_code]
    EXEC --> VR[validate_result]
    VR -->|error, attempt < max_retries| CODE
    VR -->|ok or attempt >= max| SEND([END])
```

### Các node — orchestrator

| Node | Đầu vào | Đầu ra | LLM calls |
|---|---|---|---|
| `intent` | user message | `intent ∈ {analysis, chitchat}` | 1 (nhỏ, structured) |
| `rewrite` | user message + history | `rewritten_query`, `hypothetical_answer`, `multi_queries` (3 LLM call **song song** qua `asyncio.gather`) | 3 |
| `retrieval` | rewrite output | `retrieved_files: list[dict]` (qua `retrieve_fn`) | 0 (chat: ParadeDB BM25 + vector hybrid; batch: skip vì pre-seeded) |
| `verify_coverage` | `retrieved_files` | route `solve` (nếu có file) hoặc `no_files` (short-circuit) | 0 |
| `solve` | question + `retrieved_files` | invoke `PandasSolver.ainvoke(...)` → `last_result`, `last_code`, `last_error` | (đếm trong sub-graph) |
| `format_answer` | question + `last_result` + `last_code` | assistant message (streaming) | 1 |
| `no_files` | — | assistant "không tìm được file phù hợp" | 0 (template) |
| `chitchat` | messages | assistant reply | 1 (streaming) |

### Các node — PandasSolver

| Node | Đầu vào | Đầu ra | LLM calls |
|---|---|---|---|
| `profile_and_ground` | `tables` (từ retrieval) | compact schema context + profile cache | 0 |
| `codegen` | question + schema context (+ `error` nếu retry) | `code` (Pandas script) | 1 (`get_codegen_llm`, low-temp) |
| `validate_code` | `code` | pass or `error` (AST whitelist, scoped `read_csv`, require `result`) | 0 |
| `execute_code` | `code` | `result` hoặc `error` (sandbox exec) | 0 |
| `validate_result` | `result` | pass hoặc `error` (`guard_result` lift `result` + `evidence` from stdout; reject None/NaN/Inf/non-zero exit) | 0 |

Retry ≤ `max_retries` (default 2), quyết định bởi `route_after_validate_result` dựa vào `state["error"]` và `state["attempt"]`.

### State

- **`TabularState`** (orchestrator, `agents/tabular_agent/state.py`), reset per-turn qua `_fresh_turn_state()`:
  - Persistent (checkpointed): `messages`, `intent`
  - Reset mỗi turn: `rewritten_query`, `hypothetical_answer`, `multi_queries`, `retrieved_files`, `last_code`, `last_result`, `last_error`, `debug`
- **`SolveState`** (sub-graph, `agents/tabular_agent/pandas_solver/state.py`) — riêng biệt: `question`, `tables`, `code`, `attempt`, `error`, `result`, `debug`, `session_id`, …

### Retrieval contract

```python
async def retrieve_fn(
    queries: list[str],        # [rewritten_query, *multi_queries]
    hyde_text: str | None,     # hypothetical_answer
    top_k: int,
) -> list[dict]:                # [{"csv_path", "description", "score", ...}, ...]
```

Two backends selectable via `RETRIEVER_BACKEND` (default `paradedb`):

- **`paradedb`** (`rag/retriever/paradedb.py`): native BM25 (`pg_search` Tantivy) + pgvector cosine fused per-query via weighted RRF (BM25 0.6, vector 0.4, k=60), then `rrf_merge_by_key` across query variants. SQL core:
  ```sql
  WITH bm25 AS (
    SELECT id, csv_path, description,
           row_number() OVER (ORDER BY paradedb.score(id) DESC) AS r
    FROM csv_catalog WHERE session_id = :sid AND doc_text @@@ :q LIMIT :fetch
  ),
  sem AS (
    SELECT id, csv_path, description,
           row_number() OVER (ORDER BY embedding <=> CAST(:emb AS vector)) AS r
    FROM csv_catalog WHERE session_id = :sid LIMIT :fetch
  )
  SELECT COALESCE(bm25.csv_path, sem.csv_path), COALESCE(bm25.description, sem.description),
         (COALESCE(0.6/(60+bm25.r),0) + COALESCE(0.4/(60+sem.r),0)) AS score
  FROM bm25 FULL OUTER JOIN sem USING (id) ORDER BY score DESC LIMIT :top_k
  ```
- **`local`** (`rag/retriever/inmemory.py`): in-memory BM25 + numpy cosine, file-catalog-based. Used by `pipeline.runner` via `load_inmemory_retriever`; not supported for chat sessions.
- **Factory** (`rag/retriever/factory.py`): `make_retrieve_fn(session_id)` dispatches based on `settings.retriever_backend`.
- **Batch** (`pipeline/runner.py`): `InMemoryHybridRetriever.retrieve(question, top_k=5)` runs before graph, seeds `retrieved_files` → `retrieval_node` skips `retrieve_fn`.

### Tools

**Không còn tool nào.** Orchestrator là deterministic graph; LLM chỉ đóng vai trò node (`intent`, `rewrite`, `codegen`, `format_answer`, `chitchat`), không có ReAct loop.

Các helper module (async function, KHÔNG phải `@tool`) trong `pandas_solver/helpers/`:

| Helper | Chức năng |
|---|---|
| `profile.py::profile_file_core` | Profile CSV/XLSX + content-hash cache |
| `grounding.py` | Build compact schema context từ profile |
| `validation.py` | AST whitelist import (`pandas`, `numpy`) + scoped `read_csv` path + require `result` assignment |
| `guards.py::guard_result` | Lift `result` + trimmed stdout (`evidence`); reject `None` / NaN / Inf / non-zero exit |

---

## 3. Chat data path — upload → index → retrieve

```mermaid
sequenceDiagram
    participant U as User
    participant API as /api/upload
    participant BG as Background task
    participant PROF as profile_file
    participant LLM as LLM (Gemini flash)
    participant EMB as bi-encoder<br/>(bkai-foundation-models)
    participant PG as ParadeDB<br/>(csv_catalog: BM25 + vector)
    participant IS as file_index_status

    U->>API: POST file (multipart)
    API->>API: SAFE_FILENAME + ALLOWED_EXTENSIONS
    API->>IS: upsert(status="pending")
    API->>BG: _index_file(sid, path)
    API-->>U: 202 Accepted

    BG->>PROF: profile CSV
    BG->>BG: build_catalog_entry(profile)<br/>→ {description, keywords, key_items}
    BG->>LLM: DESCRIBE.format(compact=...)
    LLM-->>BG: {description, keywords}
    BG->>BG: doc_text = build_index_text(entry)
    BG->>EMB: embed_query(doc_text)
    BG->>PG: upsert(session_id, doc_id, csv_path,<br/>description, keywords, key_items,<br/>doc_text, embedding[768])
    BG->>IS: upsert(status="ready")

    U->>API: GET /api/session/{sid}/files
    API->>IS: list_for_session
    API-->>U: [{filename, status, error_msg, updated_at}, ...]
```

### Schema DB (Postgres 17 + ParadeDB = `pgvector` + `pg_search`)

```sql
csv_catalog (
    id           serial PK,
    session_id   text  INDEX,
    doc_id       text,
    csv_path     text,
    description  text,
    keywords     text[],
    key_items    text[],                   -- parity với InMemoryHybridRetriever entry
    doc_text     text NOT NULL,            -- build_index_text(entry): fed vào BM25 (@@@)
    embedding    vector(768),
    created_at   timestamptz,
    UNIQUE(session_id, doc_id)
)
-- Indexes:
--   csv_catalog_embedding_hnsw  USING hnsw (embedding vector_cosine_ops)
--   csv_catalog_bm25            USING bm25 (id, doc_text, session_id) WITH (key_field='id')

file_index_status (
    id          serial PK,
    session_id  text  INDEX,
    filename    text,
    status      text,        -- pending / ready / failed
    error_msg   text NULL,
    updated_at  timestamptz,
    UNIQUE(session_id, filename)
)
```

Alembic baseline (`alembic/versions/0001_baseline_paradedb.py`) tạo cả hai extension (`vector`, `pg_search`) + HNSW + BM25 index.

Hybrid search SQL: xem mục 2 (`WITH bm25 AS ... sem AS ... FULL OUTER JOIN`).

### Multi-query retrieval fusion (chat)

```mermaid
flowchart LR
    Q["câu hỏi user"]

    subgraph REWRITE["rewrite_node (3 LLM song song)"]
        R1["rewritten_query"]
        R2["multi_queries: [v1, v2]"]
        R3["hypothetical_answer (HyDE)"]
    end

    Q --> R1 & R2 & R3

    subgraph EMB["1 batch embed"]
        E["embed_documents(dedupe(R1 ∪ R2 ∪ R3))"]
    end

    R1 & R2 & R3 --> EMB

    subgraph SEARCH["asyncio.gather N searches (per query text)"]
        S1["ParadeDB hybrid CTE (BM25 + vector)<br/>(query[0], emb[0])"]
        S2["ParadeDB hybrid CTE (BM25 + vector)<br/>(query[1], emb[1])"]
        S3["ParadeDB hybrid CTE (BM25 + vector)<br/>(query[k], emb[k])"]
    end

    EMB --> S1 & S2 & S3

    S1 & S2 & S3 --> RRF["rrf_merge_by_key<br/>key=csv_path, k=60"]
    RRF --> OUT["top_k dicts với RRF score"]
```

Chi tiết ở `src/rag/retriever/paradedb.py::ParadeDBHybridRetriever.retrieve`; dispatch backend ở `src/rag/retriever/factory.py::make_retrieve_fn`; helper fusion ở `src/rag/retriever/rrf.py::rrf_merge_by_key`.

---

## 4. Batch pipeline — `pipeline/runner.py`

```mermaid
flowchart TD
    Q["questions.json"]
    CAT["catalog.json"]

    subgraph BUILD["Offline build (chạy trước)"]
        B1["rag.catalog.bctc / .general"]
        B1 --> CAT
    end

    subgraph LOAD["load_inmemory_retriever"]
        L1["catalog.json → BM25Retriever + SemanticIndex"]
        L1 --> HR["InMemoryHybridRetriever"]
    end

    CAT --> LOAD

    subgraph RUN["asyncio.gather (concurrency=5)"]
        PER["for mỗi question:<br/>tables = retriever.retrieve(q, top_k=5)<br/>agent = TabularAgent(session_id=uuid)<br/>result, code = await agent.run(q, tables, data_dir)"]
    end

    Q --> RUN
    LOAD --> RUN

    RUN --> OUT["predictions.json"]
```

`TabularAgent.run()`:
1. Stage các file trong `tables` vào session workspace (symlink → hardlink → copy fallback).
2. Stage `_profiler.py` để sandbox load được.
3. Compile inputs với `retrieved_files = tables` + `session_id` → graph skip `retrieval_node`, đi thẳng `verify_coverage` → `solve` → `format_answer`.
4. `asyncio.wait_for(graph.ainvoke, timeout=agent_run_timeout_seconds)`.
5. Cleanup workspace.
6. Return `(last_result, last_code)`.

Output shape:
```json
{
  "id": "q1",
  "question": "...",
  "relevant_docs": ["VNM_kqkd_2024", "..."],
  "relevant_tables": ["VNM_kqkd_2024|0", "..."],
  "csv_path": "data/VNM_kqkd_2024.csv",
  "pandas_query": "result = ...",
  "answer": 62535000000000.0
}
```

---

## 5. Cấu trúc thư mục

```
src/
├── agents/
│   ├── base/                       # BaseAgent
│   └── tabular_agent/
│       ├── agent.py                # TabularAgent (run + stream), instantiate PandasSolver
│       ├── graph.py                # build_graph + route_after_intent / route_after_verify_coverage
│       ├── node.py                 # intent, rewrite, retrieval, verify_coverage, solve, format_answer, chitchat, no_files
│       ├── state.py                # TabularState + _fresh_turn_state
│       ├── prompt.py               # FORMAT_ANSWER_PROMPT, NO_FILES_ANSWER, SOLVE_FAILED_ANSWER, CHITCHAT_SYSTEM_PROMPT
│       ├── helpers.py
│       └── pandas_solver/            # Compiled sub-graph invoked from orchestrator's `solve` node
│           ├── agent.py            # PandasSolver(BaseAgent) — get_codegen_llm (low-temp)
│           ├── graph.py            # build_solve_graph (max_retries=2)
│           ├── node.py             # profile_and_ground, codegen, validate_code, execute_code, validate_result
│           ├── state.py            # SolveState TypedDict
│           ├── prompt.py           # get_codegen_system + GENERAL_DATA_RULES (+ optional BCTC)
│           └── helpers/            # async functions (KHÔNG phải @tool)
│               ├── profile.py     # profile_file_core (content-hash cache)
│               ├── grounding.py   # compact schema context
│               ├── validation.py  # AST whitelist + scoped read_csv + require `result`
│               └── guards.py      # guard_result
│
├── rag/
│   ├── catalog/                    # bctc.py, general.py (build_catalog_entry + build_index_text), prompt.py (DESCRIBE)
│   ├── parser/                     # llm_parser.py (ParsedQuery)
│   └── retriever/
│       ├── bm25.py                 # BM25Retriever (in-memory)
│       ├── semantic.py             # SemanticIndex + get_embeddings
│       ├── inmemory.py             # InMemoryHybridRetriever (RRF over BM25 + semantic) — batch
│       ├── paradedb.py             # ParadeDBHybridRetriever (native BM25 + vector CTE) — chat
│       ├── factory.py              # make_retrieve_fn(session_id) — dispatch theo RETRIEVER_BACKEND
│       ├── sql/hybrid_search.sql   # CTE weighted RRF query, load qua Path.read_text
│       └── rrf.py                  # rrf_fuse + rrf_merge_by_key
│
├── db/
│   ├── models.py                   # CsvCatalog (doc_text, key_items, embedding), FileIndexStatus
│   ├── engine.py                   # AsyncEngine + AsyncSessionLocal
│   ├── catalog_store.py            # upsert / delete_session (search() removed — hybrid SQL sống trong paradedb.py)
│   └── index_status_store.py       # upsert_status / list_for_session / delete_session
│
├── api/
│   ├── server.py                   # FastAPI app + AsyncSqliteSaver
│   ├── deps.py                     # get_or_create_agent — inject retrieve_fn từ factory
│   ├── openai_adapter.py
│   └── routers/
│       ├── ui.py                   # /
│       ├── sessions.py             # /api/session, /api/upload/{sid}, /api/session/{sid}/files
│       └── chat.py                 # /api/chat/stream (SSE)
│
├── pipeline/runner.py              # Batch runner
├── llm/factory.py                  # get_chat_model + get_embeddings routing
├── tools/
│   ├── sandbox.py                  # local + docker backend, stage_workspace_file
│   └── profiler.py                 # profile_file (columns, samples, hash cache)
├── eval/                           # score_retrieval / score_answer / score_execution / run_eval
├── schemas/retrieval.py            # RetrievedTable, ParsedQuery dataclasses
└── config.py                       # pydantic settings

alembic/versions/                   # 0001_baseline_paradedb (vector + pg_search + HNSW + BM25 index)
docker-compose.yml                  # paradedb/paradedb:latest-pg17
```

---

## 6. Testing pyramid

```
tests/
├── conftest.py                 # sys.path + shared fixtures
├── unit/
│   ├── rag/
│   │   ├── test_bm25.py
│   │   ├── test_rrf.py
│   │   ├── test_catalog_prompt.py    # P0 guard: DESCRIBE.format() không KeyError
│   │   └── test_compact_profile.py   # _compact_profile / _key_items_from_profile / _llm_describe
│   ├── agent/
│   │   ├── test_state.py             # _fresh_turn_state (reset scratch fields)
│   │   ├── test_prompt.py            # FORMAT_ANSWER_PROMPT / NO_FILES_ANSWER / CHITCHAT_SYSTEM_PROMPT
│   │   ├── test_routing.py           # route_after_intent, route_after_verify_coverage, route_after_validate_result
│   │   └── test_graph.py             # TabularAgent instantiation + orchestrator + PandasSolver sub-graph nodes
│   ├── tools/
│   │   ├── test_sandbox.py           # stage_workspace_file + execute_python
│   │   └── test_profiler_cache.py    # content-hash cross-session cache
│   ├── llm/test_factory_routing.py
│   └── db/
│       ├── test_catalog_store.py     # ON CONFLICT + score rounding + DELETE
│       └── test_index_status_store.py
├── integration/
│   ├── test_index_file_flow.py       # sessions._index_file happy path + failure
│   ├── test_retrieve_fn.py           # multi-query + HyDE + RRF + edge cases
│   ├── test_pipeline_batch.py        # runner output schema
│   └── test_stream_timeout.py        # TabularAgent.stream outer timeout
├── api/
│   └── test_files_endpoint.py        # GET /api/session/{sid}/files (TestClient)
└── live/
    ├── test_index_e2e.py             # RUN_LIVE_TESTS=1, cần Postgres + LLM + local emb
    └── test_endpoints_live.py        # cần API server chạy + test_data/*.csv
```

Chạy default (không cần Postgres/LLM): `pytest tests -q --ignore=tests/live`.

---

## 7. Rủi ro & mitigation

| Rủi ro | Vị trí | Mitigation hiện tại |
|---|---|---|
| Prompt template dùng `{}` cho JSON làm `.format()` throw `KeyError` | `rag/catalog/prompt.py::DESCRIBE` | Escape `{{`/`}}`; test guard ở `tests/unit/rag/test_catalog_prompt.py` |
| Chat retrieval bỏ phí `rewritten_query` + `multi_queries` (chỉ dùng HyDE 1-shot) | `api/deps.py` | Đã rewrite thành multi-query + HyDE + RRF fusion (chi tiết mục 3) |
| Sandbox exec timeout / crash làm state stuck | `tools/sandbox.py`, graph | Timeout ở sandbox + `asyncio.wait_for` ở `run()` + deadline-per-iteration ở `stream()` |
| Per-turn state carry qua checkpointer làm câu sau lộn với câu trước | chat `.stream()` | `_fresh_turn_state()` reset scratch fields mỗi turn; `messages` giữ qua `thread_id` |
| Batch pre-seed `retrieved_files` bỏ qua rewrite/HyDE | `pipeline/runner.py` | Đã chấp nhận trade-off giữ eval baseline; option unify: inject `retrieve_fn = InMemoryHybridRetriever.retrieve` khi cần |
| Path traversal qua filename upload | `api/sessions.py`, `tools/sandbox.py` | `SAFE_FILENAME` + `SAFE_SESSION_ID` regex + `Path.resolve()` scope check |
| Vector search sequential scan khi scale | `csv_catalog.embedding` | Đã tạo HNSW `vector_cosine_ops` + BM25 index trong `0001_baseline_paradedb` |
| Storage drift giữa `catalog.json` (batch) và Postgres (chat) | `rag/catalog/*` vs `db/catalog_store` | Phase 1 đã unify: cả hai flow đều gọi `build_catalog_entry` + `build_index_text` từ `rag/catalog/general.py` |
