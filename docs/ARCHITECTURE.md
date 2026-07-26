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

    subgraph GRAPH["Shared LangGraph (TabularAgent) — deterministic, one flat graph"]
        G["(orchestrate | plan_query) → (direct_answer | retrieval → verify_coverage → solve → format_answer)"]
    end

    CH --> GRAPH
    AGENT --> GRAPH
```

Điểm chung: cả hai đều compile cùng một graph. Khác biệt duy nhất ở khâu retrieval — chat inject `retrieve_fn` gọi ParadeDB (BM25 + vector hybrid trong Postgres), batch pre-seed `retrieved_files` từ `InMemoryHybridRetriever` và bỏ qua node retrieval.

---

## 2. LangGraph — `agents/tabular_agent/graph.py`

Graph là **deterministic**, **không có tool** ở cấp orchestrator. Mọi LLM call nằm trong node cụ thể (`orchestrate`/`plan_query`, `verify_coverage`, `solve`, `format_answer`, `direct_answer`). REPL loop được implement **inline trong `solve_node`** (không còn sub-graph riêng); LLM gọi tool `run_code` iteratively tới `REPL_MAX_STEPS`.

### Graph flow

```mermaid
flowchart TD
    START([START]) --> ENTRY{{workflow_mode?}}

    ENTRY -->|chat| ORCH[orchestrate]
    ENTRY -->|competition| PLAN[plan_query]

    ORCH -->|analysis| RETRIEVE[retrieval]
    ORCH -->|chitchat / no_data_needed| DIRECT[direct_answer]
    ORCH -->|reuse_previous| SOLVE

    PLAN --> RETRIEVE

    RETRIEVE --> VERIFY[verify_coverage]

    VERIFY -->|có file| SOLVE[solve<br/>profile + REPL loop + guard]
    VERIFY -->|rỗng| NOFILES[no_files]

    SOLVE --> FORMAT[format_answer]

    FORMAT --> END1([END])
    NOFILES --> END2([END])
    DIRECT --> END3([END])
```

### Các node

| Node | Đầu vào | Đầu ra | LLM calls |
|---|---|---|---|
| `orchestrate` (chat) | user message + short history | structured `OrchestrationOutput`: intent + `rewritten_query` + `hypothetical_answer` + `multi_queries` + `retrieval_decision` | 1 (structured) |
| `plan_query` (competition) | user message (single-turn) | structured `QueryPlanOutput`: `rewritten_query` + `hypothetical_answer` + `multi_queries` | 1 (structured) |
| `direct_answer` | orchestrate output | assistant reply (chitchat / “không cần dữ liệu”) | 1 (streaming) |
| `retrieval` | plan output | `retrieved_files: list[RetrievedTable]` (qua `retrieve_fn`) | 0 (chat: ParadeDB BM25 + vector; batch: skip vì pre-seeded) |
| `verify_coverage` | question + `retrieved_files` | structured decision → `solve` hoặc `no_files` | 1 (structured) |
| `solve` | question + `retrieved_files` | `last_result`, `last_code`, `last_evidence`, `last_source_files`, `last_error` | 1–`REPL_MAX_STEPS` (LLM gọi tool `run_code`, tự sửa qua stdout/traceback) |
| `format_answer` | question + `last_result` + `last_code` | assistant message (streaming) | 1 |
| `no_files` | — | assistant “không tìm được file phù hợp” | 0 (template) |

Không có retry loop riêng — LLM tự sửa lỗi qua ToolMessage trong `solve_node` (tối đa `REPL_MAX_STEPS = 10` bước). Guards trong `solve/guards.py::guard_result` reject `None`/NaN/Inf/non-zero exit; profile step trong `solve/profile.py` build schema context với content-hash cache; grounding trong `solve/grounding.py` compact schema cho prompt.

### State

- **`TabularState`** (`agents/tabular_agent/state.py`) — một state duy nhất, reset per-turn qua `_fresh_turn_state()`:
  - Persistent (checkpointed): `messages`, `retrieved_files` (giữ lại để `reuse_previous` bỏ qua retrieval)
  - Reset mỗi turn: `rewritten_query`, `hypothetical_answer`, `multi_queries`, `retrieval_decision`, `reuse_files`, `resolved_question`, `direct_answer`, `last_code`, `last_result`, `last_error`, `last_evidence`, `last_source_files`, `last_repl_steps`
- Structured output schemas ở `agents/tabular_agent/schemas.py`: `OrchestrationOutput`, `QueryPlanOutput`, `VerifyCoverageOutput`.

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

Ở cấp orchestrator: **không có tool nào**. Chỉ node `solve` bind một tool duy nhất `run_code` (execute Python trong sandbox) cho LLM gọi trong REPL loop.

Các helper module (async function, KHÔNG phải `@tool`) trong `agents/tabular_agent/solve/`:

| Helper | Chức năng |
|---|---|
| `profile.py::profile_file_core` | Profile CSV/XLSX + content-hash cache |
| `grounding.py` | Build compact schema context từ profile (`build_solve_context` / `format_solve_context`) |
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

    subgraph REWRITE["orchestrate / plan_query (1 LLM structured output)"]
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
3. Compile inputs với `retrieved_files = tables` + `session_id` + `reuse_files=True` → graph skip retrieval, đi thẳng `plan_query` → `verify_coverage` → `solve` → `format_answer`.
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
│       ├── agent.py                # TabularAgent (run + stream)
│       ├── graph.py                # build_graph + routing (orchestrate/plan_query → retrieval → verify → solve → format)
│       ├── node.py                 # orchestrate, plan_query, direct_answer, retrieval, verify_coverage, solve, format_answer, no_files
│       ├── state.py                # TabularState + _fresh_turn_state
│       ├── schemas.py              # OrchestrationOutput, QueryPlanOutput, VerifyCoverageOutput (Pydantic)
│       ├── prompt.py               # ORCHESTRATE_PROMPT, COMPETITION_QUERY_PLAN_PROMPT, VERIFY_COVERAGE_PROMPT, get_repl_system, get_format_answer_system
│       ├── utils.py                # compact_messages, get_last_human_content, parse_execute_python_result
│       └── solve/                  # inline helpers for solve_node (KHÔNG phải sub-graph)
│           ├── profile.py          # profile_file_core (content-hash cache)
│           ├── grounding.py        # build_solve_context / format_solve_context
│           └── guards.py           # guard_result (lift result + evidence, reject None/NaN/Inf)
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
│   │   ├── test_prompt.py            # ORCHESTRATE / COMPETITION_QUERY_PLAN / format_answer / no_files templates
│   │   ├── test_routing.py           # route_after_orchestrate, route_after_verify_coverage
│   │   ├── test_graph.py             # TabularAgent instantiation + full graph nodes
│   │   ├── test_solve_node.py        # inline REPL loop happy path + retry-on-error
│   │   └── solve/                    # profile / grounding / guards unit tests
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
| Chat retrieval bỏ phí `rewritten_query` + `multi_queries` (chỉ dùng HyDE 1-shot) | `api/deps.py` | Node `orchestrate` gom intent + rewrite + HyDE + multi-query trong 1 structured call, feed cả 3 vào retriever + RRF fusion (mục 3) |
| Sandbox exec timeout / crash làm state stuck | `tools/sandbox.py`, graph | Timeout ở sandbox + `asyncio.wait_for` ở `run()` + deadline-per-iteration ở `stream()` |
| Per-turn state carry qua checkpointer làm câu sau lộn với câu trước | chat `.stream()` | `_fresh_turn_state()` reset scratch fields mỗi turn; `messages` giữ qua `thread_id` |
| Batch pre-seed `retrieved_files` bỏ qua rewrite/HyDE | `pipeline/runner.py` | Đã chấp nhận trade-off giữ eval baseline; option unify: inject `retrieve_fn = InMemoryHybridRetriever.retrieve` khi cần |
| Path traversal qua filename upload | `api/sessions.py`, `tools/sandbox.py` | `SAFE_FILENAME` + `SAFE_SESSION_ID` regex + `Path.resolve()` scope check |
| Vector search sequential scan khi scale | `csv_catalog.embedding` | Đã tạo HNSW `vector_cosine_ops` + BM25 index trong `0001_baseline_paradedb` |
| Storage drift giữa `catalog.json` (batch) và Postgres (chat) | `rag/catalog/*` vs `db/catalog_store` | Phase 1 đã unify: cả hai flow đều gọi `build_catalog_entry` + `build_index_text` từ `rag/catalog/general.py` |
