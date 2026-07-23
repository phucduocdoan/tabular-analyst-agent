# Kiến trúc hệ thống — tabular-analyst-agent

> Chat/batch RAG trên dữ liệu bảng (CSV/XLSX). Chat qua FastAPI SSE với pgvector session-scoped; batch qua CLI với HybridRetriever + catalog.json. Cùng chia sẻ một compiled LangGraph.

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
        R["HybridRetriever.retrieve<br/>(BM25 + semantic + RRF)"]
        AGENT["TabularAgent.run(<br/>question, tables, data_dir)"]
        OUT["predictions.json<br/>{id, answer, relevant_docs,<br/>relevant_tables, csv_path, pandas_query}"]
        Q --> R
        CAT --> R
        R --> AGENT --> OUT
    end

    subgraph GRAPH["Shared LangGraph (TabularAgent)"]
        G["intent → rewrite → retrieval → agent ⇄ tools → self_correct"]
    end

    CH --> GRAPH
    AGENT --> GRAPH
```

Điểm chung: cả hai đều compile cùng một graph. Khác biệt duy nhất ở khâu retrieval — chat inject `retrieve_fn` gọi pgvector, batch pre-seed `retrieved_files` từ `HybridRetriever` và bỏ qua node retrieval.

---

## 2. LangGraph — `agents/tabular_agent/graph.py`

```mermaid
flowchart TD
    START([START]) --> INTENT[intent]

    INTENT -->|analysis| REWRITE[rewrite]
    INTENT -->|chitchat / clarification| AGENT

    REWRITE --> RETRIEVE[retrieval]
    RETRIEVE --> AGENT[agent]

    AGENT -->|tool_calls| TOOLS[tools]
    AGENT -->|no result, analysis| FORCE[force_tool]
    AGENT -->|otherwise| END1([END])

    TOOLS -->|last_error, attempts < max| SELF[self_correct]
    TOOLS -->|attempts >= max| END2([END])
    TOOLS -->|no error| AGENT

    SELF --> AGENT
    FORCE --> AGENT
```

### Các node

| Node | Đầu vào | Đầu ra | LLM calls |
|---|---|---|---|
| `intent` | user message | `intent ∈ {analysis, chitchat, clarification}` | 1 (nhỏ, structured) |
| `rewrite` | user message + history | `rewritten_query`, `hypothetical_answer`, `multi_queries` (3 LLM call **song song** qua `asyncio.gather`) | 3 |
| `retrieval` | rewrite output | `retrieved_files: list[dict]` (qua `retrieve_fn`) | 0 (chat: pgvector cosine; batch: skip vì pre-seeded) |
| `agent` | messages + retrieved_files | assistant message (có thể chứa `tool_calls`) | 1 (streaming) |
| `tools` | `tool_calls` | `ToolMessage`, cập nhật `last_result` / `last_code` / `last_error` / `retrieved_files` (từ `search_tables`) | 0 |
| `self_correct` | `last_error + last_code` | assistant fix message | 1 |
| `force_tool` | (khi analysis mà agent không gọi tool) | inject prompt bắt buộc gọi tool | 0 |

### State — `TabularState`

Reset per-turn qua `_fresh_turn_state()`:
- Persistent (checkpointed): `messages`, `intent`
- Reset mỗi turn: `rewritten_query`, `hypothetical_answer`, `multi_queries`, `retrieved_files`, `attempt`, `last_code`, `last_result`, `last_error`, `tool_guard_count`, `debug`

### Retrieval contract

```python
async def retrieve_fn(
    queries: list[str],        # [rewritten_query, *multi_queries]
    hyde_text: str | None,     # hypothetical_answer
    top_k: int,
) -> list[dict]:                # [{"csv_path", "description", "score", ...}, ...]
```

- **Chat** (`api/deps.py::make_pgvector_retrieve_fn`):
  1. Dedupe `queries + [hyde_text]`.
  2. Batch embed 1 lần bằng `embed_documents`.
  3. `asyncio.gather` N pgvector cosine searches với `fetch_k = top_k * 2`.
  4. `rrf_merge_by_key(ranked_lists, key="csv_path", top_k=top_k)`.
- **Batch** (`pipeline/runner.py`): `HybridRetriever.retrieve(question, top_k=5)` chạy trước graph, seed `retrieved_files` vào state → `retrieval_node` không cần gọi `retrieve_fn`.

### Tools

| Tool | Chức năng | Xuất hiện trong |
|---|---|---|
| `profile_file(filename)` | Trả về columns + samples + hash-cached profile | Câu hỏi schema/exploration |
| `search_tables(query)` | Lấy candidates từ `retrieve_fn` (chat) hoặc catalog (batch) → parse ngược vào `retrieved_files` | Khi cần tìm file mới trong turn |
| `quick_solve(question, filenames)` | Profile → 1 LLM codegen → validate (whitelist import, scoped read_csv, `result` assignment) → sandbox execute → repair 1 lần nếu lỗi. Trả `{result, code, error, payload}` | Câu hỏi numeric có file rõ |
| `execute_python(code)` | Sandbox exec trực tiếp | Câu hỏi phức tạp cần multi-step |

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
    participant PG as pgvector<br/>(csv_catalog)
    participant IS as file_index_status

    U->>API: POST file (multipart)
    API->>API: SAFE_FILENAME + ALLOWED_EXTENSIONS
    API->>IS: upsert(status="pending")
    API->>BG: _index_file(sid, path)
    API-->>U: 202 Accepted

    BG->>PROF: profile CSV
    BG->>BG: _compact_profile → JSON gọn
    BG->>LLM: DESCRIBE.format(compact=...)
    LLM-->>BG: {description, keywords}
    BG->>EMB: embed_documents([description + keywords])
    BG->>PG: upsert(session_id, doc_id, csv_path,<br/>description, keywords, embedding[768])
    BG->>IS: upsert(status="ready")

    U->>API: GET /api/session/{sid}/files
    API->>IS: list_for_session
    API-->>U: [{filename, status, error_msg, updated_at}, ...]
```

### Schema DB (Postgres 16 + pgvector)

```sql
csv_catalog (
    id           serial PK,
    session_id   text  INDEX,
    doc_id       text,
    csv_path     text,
    description  text,
    keywords     text[],
    embedding    vector(768),
    created_at   timestamptz,
    UNIQUE(session_id, doc_id)
)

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

Cosine search:
```sql
SELECT csv_path, description,
       1 - (embedding <=> :q)::float AS score
FROM csv_catalog
WHERE session_id = :sid
ORDER BY embedding <=> :q
LIMIT :top_k;
```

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

    subgraph SEARCH["asyncio.gather N searches"]
        S1["pgvector cosine (emb[0])"]
        S2["pgvector cosine (emb[1])"]
        S3["pgvector cosine (emb[k])"]
    end

    EMB --> S1 & S2 & S3

    S1 & S2 & S3 --> RRF["rrf_merge_by_key<br/>key=csv_path, k=60"]
    RRF --> OUT["top_k dicts với RRF score"]
```

Chi tiết ở `src/api/deps.py:21-36`, helper fusion ở `src/rag/retriever/rrf.py::rrf_merge_by_key`.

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

    subgraph LOAD["load_hybrid_retriever"]
        L1["catalog.json → BM25Retriever + SemanticIndex"]
        L1 --> HR["HybridRetriever"]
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
3. Compile inputs với `retrieved_files = tables` → graph không gọi `retrieval_node`.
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
│       ├── graph.py                # build_graph + routing
│       ├── node.py                 # node factories
│       ├── state.py                # TabularState + ParsedQuery + _fresh_turn_state
│       ├── prompt.py               # general-first + BCTC layer
│       ├── helpers.py
│       └── tools/
│           ├── registry.py         # make_tools
│           ├── profile.py          # profile_file
│           ├── search.py           # search_tables
│           └── quick_solve/
│               ├── quick_solve.py  # main tool
│               ├── grounding.py    # candidate schema context
│               ├── guards.py       # numeric result validation
│               └── validation.py   # AST-based code check
│
├── rag/
│   ├── catalog/                    # bctc.py, general.py, prompt.py (DESCRIBE)
│   ├── parser/                     # llm_parser.py (ParsedQuery)
│   └── retriever/
│       ├── bm25.py                 # BM25Retriever
│       ├── semantic.py             # SemanticIndex + get_embeddings
│       ├── hybrid.py               # HybridRetriever (RRF over BM25 + semantic)
│       └── rrf.py                  # rrf_fuse + rrf_merge_by_key
│
├── db/
│   ├── models.py                   # CsvCatalog, FileIndexStatus
│   ├── engine.py                   # AsyncEngine + AsyncSessionLocal
│   ├── catalog_store.py            # upsert / search / delete_session
│   └── index_status_store.py       # upsert_status / list_for_session / delete_session
│
├── api/
│   ├── server.py                   # FastAPI app + AsyncSqliteSaver
│   ├── deps.py                     # make_pgvector_retrieve_fn (multi-query + HyDE + RRF)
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

alembic/versions/                   # 0001_create_csv_catalog, 0002_add_file_index_status
docker-compose.yml                  # postgres + pgvector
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
│   │   ├── test_state.py
│   │   ├── test_prompt.py
│   │   ├── test_routing.py           # route_after_tools, search_tables parsing
│   │   └── test_graph.py             # TabularAgent instantiation + graph nodes
│   ├── tools/
│   │   ├── test_sandbox.py           # stage_workspace_file + execute_python
│   │   ├── test_quick_solve.py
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
| Batch pre-seed `retrieved_files` bỏ qua rewrite/HyDE | `pipeline/runner.py` | Đã chấp nhận trade-off giữ eval baseline; option unify: inject `retrieve_fn = HybridRetriever.retrieve` khi cần |
| Path traversal qua filename upload | `api/sessions.py`, `tools/sandbox.py` | `SAFE_FILENAME` + `SAFE_SESSION_ID` regex + `Path.resolve()` scope check |
| pgvector thiếu ANN index → sequential scan khi scale | `csv_catalog.embedding` | Chưa xử lý (roadmap ở `docs/RAG_GAPS.md::GAP 3`) |
| Storage drift giữa `catalog.json` (batch) và pgvector (chat) | `rag/catalog/*` vs `db/catalog_store` | Chấp nhận trong giai đoạn refactor; unify sau khi có data thi thật |
