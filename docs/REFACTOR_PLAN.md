# Refactor Plan: Tabular Agent Graph + Deterministic Orchestrator + PandasSolver Sub-graph

> **Status**: `quick_solve` tool đã bị **loại bỏ** (2026-07-24) và thay bằng compiled `PandasSolver` sub-graph. Xem Step 14 bên dưới cho changelog.
> **Last updated**: 2026-07-25 (post REPL-loop migration).
> **Scope**: Applies to `src/` and `tests/`. `src_legacy/` is intentionally left unchanged.

> **Phase 1 — Done**: Preprocessing unified (`build_catalog_entry` + `build_index_text` used by both batch and chat); `InMemoryHybridRetriever` renamed from `HybridRetriever`; `doc_text` + `key_items` columns added to `csv_catalog` baseline migration.
> **Phase 2 — Done**: ParadeDB native BM25+vector backend wired (`paradedb.py` + `factory.py`); `make_pgvector_retrieve_fn` replaced by `make_retrieve_fn`; `_index_file` persists `doc_text` + `key_items`; `RETRIEVER_BACKEND=paradedb` is now the default.
> **Phase 3 — Done**: PandasSolver codegen+retry flow replaced by REPL loop — LLM gọi tool `run_code` iteratively, tự sửa qua stdout/traceback. Graph giảm từ 5 node + retry xuống 3 node tuyến tính.

---

## Current State

The old plan assumed two parallel code-generation paths:

- a fast/hybrid runner path through `modules/code/*`;
- a LangGraph agent path through `agents/tabular_agent/*`.

That is no longer true for `src/`.

Current `src` state (post-inline-solve refactor):

- `src/pipeline/runner.py` has no `fast` / `hybrid` / `agent` mode switch.
- Batch uses `TabularAgent.run()`.
- Chat/API uses `TabularAgent.stream()`.
- Both call the same compiled LangGraph.
- **Orchestrator là deterministic**: `intent → (chitchat | rewrite → retrieval → verify_coverage → solve → format_answer)`. Không còn `agent`/`tools`/`self_correct`/`force_tool`.
- **`solve` là single node inline trong `node.py`**, helpers ở `src/agents/tabular_agent/solve/` (`profile.py`, `grounding.py`, `guards.py`, `validation.py`). Sub-graph `pandas_solver/` cũ đã xoá. Flow trong solve_node: profile files → build context → REPL loop (LLM tự gọi tool `run_code` local, ToolMessage không lưu vào state) → validate → format answer. REPL tối đa `settings.repl_max_steps=10` lần.
- **Không còn LangChain tool** (`quick_solve`, `profile_file`, `search_tables`, `execute_python` đều đã bị xoá). Mọi LLM call nằm trong node và observable qua `astream_events`.
- Old `src/modules/code/*` has been removed from active `src`.
- `src_legacy/` still contains the old implementation and should not be edited as part of this refactor.

Important caveat:

- Batch and chat share the graph object, but not the same effective retrieval contract yet.
- Batch pre-retrieves outside the graph and seeds `retrieved_files`.
- Chat starts without `retrieved_files`, so graph retrieval can run from rewrite/multi-query/HyDE.

Future RAG/DB architecture note:

- Current DB retrieval is a simple file-level semantic catalog backed by `csv_catalog`.
- It stores `session_id`, `doc_id`, `csv_path`, `description`, `keywords`, and `embedding`.
- For the current chat/upload DB path, indexing remains file-level: one `csv_catalog` row per uploaded file, with `doc_id=<filename>` and `csv_path=data/<filename>`.
- BCTC statement-level `doc_id` identity is still batch/local-only today; it becomes a DB concern only if BCTC retrieval is later moved into Postgres indexing.
- This is enough for current chat/upload retrieval, but it is not a relational RAG model yet.
- When real competition data is available, reconsider whether to add a structured raw catalog first:
  - `files` / `documents`
  - `tables` / `sheets`
  - `columns`
  - `table_profiles`
  - optional domain metadata such as company, report year, report type, period columns
  - `retrieval_chunks`
  - `embeddings` as a derived index
- Preferred direction: store raw/profiled structure in Postgres as source-of-truth, then build vector indexes from it. Vector DB should be an acceleration/retrieval layer, not the only persisted representation.
- Do not copy a deep domain-specific relationship graph until the contest data shape justifies it. For arbitrary CSV/XLSX, relationships are often inferred from column/profile evidence rather than fixed upfront.

---

## Status Matrix

| Step | Item | Status | Notes |
|---|---|---:|---|
| 1 | Gitignore + cleanup | ✅ Done | `.gitignore` contains `checkpoints.db*`, `*.db`, `workspaces/`, `predictions*`, `__pycache__/`. |
| 2 | Prompt unification | ✅ Done, redesigned | Implemented as general-first prompt functions in `src/agents/tabular_agent/prompt.py`; not via old `modules/code/prompt.py`. |
| 3 | Timeout/logging for hybrid | ⚠️ Superseded | Hybrid mode was removed from active `src`; `TabularAgent.run()` has `agent_run_timeout_seconds=180`. `mode_used`/`retry_count` logging was not added because mode switching no longer exists. |
| 4 | Full eval baseline | ⚠️ Needs rerun | Historical full-20 score exists, but current revision should be rerun after recent graph-state fixes. |
| 5 | Retrieval state field | ✅ Mostly done | `TabularState.retrieved_files` exists; retrieval node writes it; `search_tables` output is now parsed back into it. Batch still pre-seeds it. |
| 6 | `quick_solve` tool | ⛔ Superseded | Refactored into `PandasSolver` compiled sub-graph (Step 14). Old tools folder xoá. |
| 7 | Remove fast/hybrid mode | ✅ Done in `src` | `pipeline.runner` has one batch flow through `TabularAgent.run()`. `src_legacy` remains untouched. |
| 8 | Optimize workspace IO/profile cache | ✅ Done | `stage_workspace_file()` uses symlink/hardlink/copy fallback; profile cache is content-hash based. |
| 9 | Verification/no regression | ⚠️ Partial | `pytest tests -q --ignore=tests/live` → `61 passed` in reorganized `unit/`+`integration/`+`api/` layout; hard-set agent graph pass `10/10`; full-20 rerun for the current revision is still pending. |
| 10 | `/api/batch` endpoint | ❌ Not started | No batch router is currently included in `src/api/server.py`. |
| 11 | Nested config models | ❌ Not started | `src/config.py` is still a flat `Settings` model. |
| 12 | Graph-state/retry hardening | ✅ Superseded | Retry loop replaced by REPL loop (Step 15). Chat per-turn scratch reset preserved. |
| 13 | Profiler robustness | ⚠️ Partial | See Step 13. Stride-sampling added (`uniq[::step][:20]`). |
| 14 | Deterministic orchestrator + PandasSolver sub-graph | ✅ Done | See Step 14. |
| 15 | REPL-loop solve (inline) | ✅ Done | Sub-graph `pandas_solver/` xoá; solve giờ là 1 node inline trong `node.py` với helpers ở `solve/`. LLM gọi `run_code` tool tối đa `repl_max_steps=10`, ToolMessage local (không lưu state). `tool_choice="any"` (Gemini) / `"required"` (vLLM). Benchmark hard: 9/9, complex: 9/10. |

---

## Implemented Details

### Step 1 — Gitignore + Cleanup ✅

Current `.gitignore` covers:

- `checkpoints.db*`
- `*.db`
- `*.sqlite3`
- `workspaces/`
- `predictions*`
- `__pycache__/`

Remaining check before commit:

- Verify `git status --short` does not show tracked checkpoint DB files.

---

### Step 2 — Prompt Unification ✅

Implemented in `src/agents/tabular_agent/prompt.py`.

Current design:

- `BASE_AGENT_PROMPT`
- `BASE_CODEGEN_RULES`
- `BASE_PARSER_PROMPT`
- `TOOL_POLICY`
- `GENERAL_DATA_RULES`
- `BCTC_DATA_RULES`
- `BCTC_PARSER_RULES`

Public functions:

- `get_agent_prompt(schema_mode)`
- `get_codegen_rules(schema_mode)`
- `get_parser_prompt(schema_mode)`
- `get_domain_rules(schema_mode)`
- `get_data_rules(schema_mode)`
- `get_prompt(schema_mode)` as backward-compatible alias

Design decision:

- General mode is the default.
- BCTC is an optional domain layer.
- BCTC prompt no longer hard-codes operational rules like fixed `nam_truoc`/`ma_so` lookup logic.
- Codegen relies on profile context and file content samples instead of prompt hacks.

Related changes:

- `src/rag/parser/llm_parser.py` receives `schema_mode`.
- `src/agents/tabular_agent/tools/quick_solve.py` uses `get_codegen_rules(schema_mode)`.

Verification:

- `tests/unit/agent/test_prompt.py` asserts general prompt does not carry BCTC-only text such as `nam_truoc` and that BCTC mode injects the domain layer.
- `tests/unit/rag/test_catalog_prompt.py` covers the P0 DESCRIBE brace escape guard.

---

### Step 3 — Timeout/Logging For Hybrid ⚠️ Superseded

Original plan:

- Add timeout/logging to a hybrid runner with `mode_used` and `retry_count`.

Current reality:

- Active `src/pipeline/runner.py` no longer has `fast` / `hybrid` mode.
- `TabularAgent.run()` wraps graph invocation in `asyncio.wait_for(..., timeout=settings.agent_run_timeout_seconds)`.
- Sandbox execution has `execution_timeout_seconds`.

Still useful future work:

- Add per-question timing and `tool_attempt_count` to predictions.
- Add structured debug fields for `retrieval_source`, `retrieved_docs`, and `mode="graph"`.

---

### Step 4 — Baseline/Full Eval ⚠️ Needs Rerun

Historical verification from earlier passes:

- Full 20 graph run after retrieval fix:
  - file: `/tmp/predictions_20_graph_run_fixed.json`
  - weighted: `0.9959`
  - retrieval: `0.9917`
  - answer: `1.0000`
  - execution: `1.0000`

Current revision has since changed:

- prompt domain rules were simplified;
- profiler string examples increased from 3 to 20;
- profile cache version bumped to `v2`;
- sandbox exception payloads were normalized;
- graph route/attempt/search state handling was updated.

Current verified checks:

- `pytest tests -q --ignore=tests/live`: `61 passed` across the reorganized `tests/unit/`, `tests/integration/`, and `tests/api/` tree.
- Hard set through full `TabularAgent.run()` graph: `10/10 correct`
- Q15 graph smoke:
  - pred `-0.4419134986969886`
  - gold `-0.441913`
- Q18 graph smoke:
  - pred `0.06651598141187964`
  - gold `0.066516`

Remaining:

- Rerun full 20 questions on current revision before treating Step 9 as fully complete.

---

## Step 5 — Retrieval State Field ✅ Mostly Done

Current state fields in `src/agents/tabular_agent/state.py`:

- `rewritten_query`
- `hypothetical_answer`
- `multi_queries`
- `retrieved_files`
- `attempt`
- `last_code`
- `last_result`
- `last_error`
- `tool_guard_count`
- `debug`

Implemented:

- `retrieval_node` writes `retrieved_files`.
- `agent_node` injects `retrieved_files` into the system prompt as file hints.
- `force_tool` reads `retrieved_files` to suggest filenames.
- `tools_node` now parses `search_tables` JSON output and writes `retrieved_files`.

Caveat:

- Batch still pre-seeds `retrieved_files`, causing `retrieval_node` to skip. This is intentional for current eval speed/compatibility but means query rewrite/multi-query/HyDE do not affect batch retrieval.

Remaining design decision:

- Either let batch retrieval happen inside the graph, or rename pre-retrieved files to `candidate_hints` and allow graph retrieval to refine them.

---

## Step 6 — `quick_solve` Tool ⛔ Superseded (2026-07-24)

`quick_solve` LangChain tool đã bị **xoá hoàn toàn** cùng với `src/agents/tabular_agent/tools/` package. Toàn bộ logic (profile → codegen → validate → execute → repair) được refactor thành compiled sub-graph `PandasSolver`, xem **Step 14** bên dưới.

Lý do bỏ:

- LLM call bị chôn trong tool wrapper → không stream / trace / debug được từng bước.
- Retry logic nằm cả trong tool (`quick_solve` 1 lần repair) lẫn ngoài graph (`self_correct` node) → double retry, đếm attempt sai.
- Orchestrator `agent` node không route được theo state code/error vì chỉ thấy 1 tool response.
- LLM có thể "quên" gọi tool → cần `force_tool` node hack.

---

## Step 7 — Remove Fast/Hybrid Mode ✅

Implemented in active `src`:

- `src/pipeline/runner.py` has no `--mode fast|agent|hybrid`.
- Batch creates a `TabularAgent` and calls `agent.run(...)`.
- Old `src/modules/code/*` is removed from active `src`.

Not changed:

- `src_legacy/` still contains historical fast/hybrid code.
- This is intentional.

Current runner caveat:

- It still pre-retrieves outside graph:

```python
tables = retriever.retrieve(question, top_k=5)
result, last_code = await agent.run(question, tables, data_dir, debug=debug)
```

This keeps eval behavior stable, but it is not a fully unified retrieval contract.

---

## Step 8 — Workspace IO + Profile Cache ✅

Implemented:

- `stage_workspace_file(src, dst)` in `src/tools/sandbox.py`
  - local backend: symlink first;
  - fallback: hardlink;
  - fallback: copy.
- `agent.py:run()` stages selected CSVs and `_profiler.py`.
- `agent.py:stream()` stages `_profiler.py`.
- `profile_file_core()` caches profile output by `(sha256(file_content), schema_mode)`.
- Cache is stored under `workspaces/.profile_cache/`.
- Cache only writes successful profile results.
- Cache hit rewrites profile filename for same-content/different-name files.
- Profile cache version is currently `v2`.

Recent profiler improvement:

- String column examples increased from 3 to 20 in `src/tools/profiler.py`.
- This lets codegen see real row labels like totals without hard-coding domain rules into prompt.

---

## Step 9 — Verification / Regression ⚠️ Partial

Current test coverage: `pytest tests -q --ignore=tests/live` → `61 passed` across the following layout:

```
tests/
├── conftest.py            # sys.path bootstrap + shared fixtures (repo_root, catalog_path, mock_data_dir)
├── unit/
│   ├── rag/               # bm25, rrf, catalog_prompt (P0 DESCRIBE brace guard), compact_profile
│   ├── agent/             # state, prompt, routing, graph
│   ├── tools/             # sandbox, quick_solve, profiler_cache
│   ├── llm/               # factory_routing
│   └── db/                # catalog_store, index_status_store (mocks AsyncSessionLocal)
├── integration/           # index_file_flow, retrieve_fn (multi-query+HyDE+RRF), pipeline_batch, stream_timeout
├── api/                   # test_files_endpoint (TestClient, không cần lifespan/DB)
└── live/                  # env-gated: RUN_LIVE_TESTS=1 tests/live/test_index_e2e.py; live server endpoints
```

Design notes:

- No `__init__.py` files under `tests/` — pytest uses rootdir discovery. Adding `__init__.py` would collide with the `src/` package names (e.g., `tests/api` would shadow `api`).
- `tests/live/` is skipped by default via `--ignore=tests/live`, and each live module is additionally guarded by `pytest.mark.skipif` on `RUN_LIVE_TESTS`.
- `tests/unit/db/` mocks `AsyncSessionLocal` so it runs without Postgres.
- `tests/integration/test_retrieve_fn.py` verifies multi-query + HyDE dedupe, batch `embed_documents` call shape, and RRF fusion output.
- `tests/integration/test_stream_timeout.py` covers `AGENT_STREAM_TIMEOUT_SECONDS` deadline-per-iteration behavior.
- `tests/api/test_files_endpoint.py` uses `TestClient` mounted on a bare `FastAPI()` app with the router included — avoids the lifespan (checkpointer + DB engine startup) that the real `api.server:app` requires.

Covered by tests:

- catalog prompt DESCRIBE brace escape, compact profile shaping, BM25 basics, RRF fusion by key;
- prompt domain injection (general vs BCTC), route-after-tools behavior, graph state fresh-turn reset;
- sandbox structured result + timeout structured error, `quick_solve` static validation + numeric result guard, profile file hash cache;
- Gemini embedding routing;
- `catalog_store` upsert/search/delete + `file_index_status` state transitions (mocks);
- `_index_file` flow, multi-query pgvector retrieve fn, batch pipeline shape, stream timeout event;
- `GET /api/session/{sid}/files` happy path + session_id validation.

Manual/e2e checks:

- Hard set through `TabularAgent.run()` graph:
  - `mock_data/questions_hard.json`
  - result: `10/10 correct`
  - output: `/tmp/agent_graph_hard_trace_results.json`
- Q15/Q18 graph smoke after state/retry changes:
  - Q15 OK
  - Q18 OK
- Q11/Q15 graph smoke after `quick_solve` guards:
  - Q11 OK
  - Q15 OK

Still pending:

- Full 20 current-revision graph run.
- Full 20 evaluation using `eval.run_eval`.
- Chat multi-turn e2e regression to prove per-turn state does not carry stale `retrieved_files`.

---

## Step 10 — `/api/batch` Endpoint ❌ Not Started

Target:

- `POST /api/batch`
  - upload or reference `questions.json`;
  - select catalog/data dir/session;
  - return `job_id`.
- `GET /api/batch/{job_id}`
  - return status/progress/results.

Current API routers:

- `ui`
- `sessions`
- `chat`

There is no `batch` router currently included in `src/api/server.py`.

Suggested implementation:

- Add `src/api/routers/batch.py`.
- Include router in `src/api/server.py`.
- Start with in-memory job store for local use, then persist to Postgres if needed.
- Reuse `pipeline.run_batch()` initially.

Open questions:

- Does `/api/batch` require auth?
- Should jobs survive process restart?
- Should uploaded files/catalog be copied to a session workspace or referenced from an existing session?
- Should `/api/batch` use the current local JSON/in-memory retriever, or wait for the future Postgres raw catalog contract?

Recommendation:

- Defer `/api/batch` until the retrieval/catalog contract is clearer, unless the API is needed immediately for local demo.
- If implemented before then, keep it thin and reuse `pipeline.run_batch()` without introducing a second DB retrieval path.

---

## Step 11 — Nested Config Models ❌ Not Started

Current `src/config.py` is still flat:

- `google_api_key`
- `gemini_model`
- `vllm_base_url`
- `vllm_model`
- `embedding_model`
- `embedding_device`
- `database_url`
- `schema_mode`
- sandbox settings
- graph limits
- prompt memory limits

Proposed future structure:

```python
class LLMSettings(BaseModel):
    google_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    vllm_base_url: str = "http://localhost:8989/v1"
    vllm_model: str = "Qwen/Qwen2.5-7B-Instruct"

class EmbeddingSettings(BaseModel):
    model: str = "bkai-foundation-models/vietnamese-bi-encoder"
    device: str = "cuda"

class SandboxSettings(BaseModel):
    backend: Literal["local", "docker"] = "local"
    image: str = "data-chat-sandbox:latest"
    timeout_seconds: int = 25
    max_output_chars: int = 20_000

class AgentSettings(BaseModel):
    graph_recursion_limit: int = 50
    max_attempts: int = 10
    run_timeout_seconds: int = 180
    max_prompt_turns: int = 3
    max_execute_python_stdout_chars: int = 4_000

class RAGSettings(BaseModel):
    schema_mode: Literal["bctc", "general"] = "general"

class Settings(BaseSettings):
    llm: LLMSettings = LLMSettings()
    embedding: EmbeddingSettings = EmbeddingSettings()
    sandbox: SandboxSettings = SandboxSettings()
    agent: AgentSettings = AgentSettings()
    rag: RAGSettings = RAGSettings()
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5440/csvdb"
    workspace_root: Path = Path("workspaces")
    max_upload_mb: int = 30

    model_config = SettingsConfigDict(
        env_file=".env",
        env_nested_delimiter="__",
        extra="ignore",
    )
```

Recommendation:

- Do this only after graph/retrieval contract is stable.
- Keep backward-compatible aliases for one release if external `.env` files matter.

---

## Step 12 — Graph-State / Retry Hardening ✅ (finalized 2026-07-24)

Post-PandasSolver refactor, retry hardening được tinh gọn vào sub-graph:

- Sandbox exceptions normalized thành JSON error payloads.
- `PandasSolver.execute_code` node phân biệt: no-result / non-numeric / NaN / Inf / unsafe code / out-of-scope path → `state["error"]` = repairable message.
- `route_after_validate_result` chỉ đếm codegen attempt (max 2), không double-retry.
- `validate_code` node dùng AST whitelist: chỉ `pandas` + `numpy`; `pd.read_csv`/`pd.read_excel` phải scoped vào allowed files; require `result = ...`.
- `validate_result` node dùng `guard_result` reject None/bool/NaN/Inf/non-numeric.
- Compact grounded schema context build từ profile trong `profile_and_ground`.
- `_fresh_turn_state()` reset scratch fields mỗi turn (chat).

Remaining:

1. Reset per-turn execution state in checkpointed chat. ✅ Done
   - `_fresh_turn_state()` resets scratch fields for each query.
   - `stream()` keeps `messages` through `thread_id` but resets `retrieved_files`, rewrite/HyDE/multi-query state, last code/result/error, attempt, and guard count.
   - `run()` uses the same helper, then overrides `retrieved_files` with pre-retrieved batch files.

2. Unify batch/chat retrieval contract. ⚠️ Chat done, batch giữ pre-seed.
   - Chat `retrieve_fn` (dispatched qua `src/rag/retriever/factory.py::make_retrieve_fn`) consume đủ `queries` + `hyde_text`:
     - Phase 1: dedupe text, batch `embed_documents`, `asyncio.gather` N searches với `fetch_k = top_k*2`, fuse bằng `rrf_merge_by_key` (`src/rag/retriever/rrf.py:19`).
     - Phase 2: mặc định `RETRIEVER_BACKEND=paradedb` → `ParadeDBHybridRetriever` gọi 1 CTE weighted RRF (BM25 0.6 / vector 0.4) mỗi query, rồi RRF fuse across queries. Chat không còn semantic-only.
   - Batch vẫn pre-retrieve `InMemoryHybridRetriever` ngoài graph rồi seed `retrieved_files` (giữ tương thích eval).
   - Còn lại (khi có data thật):
     - Cho batch inject `retrieve_fn = InMemoryHybridRetriever.retrieve` (hoặc factory với `RETRIEVER_BACKEND=local`) và bỏ pre-seed, hoặc rename seed thành `candidate_hints` để `retrieval_node` refine.

3. Add outer timeout for `stream()`. ✅ Done
   - `settings.agent_stream_timeout_seconds` (default 180s) trong `src/config.py`.
   - `stream()` (`src/agents/tabular_agent/agent.py:150-207`) track deadline, wrap mỗi `events.__anext__()` bằng `asyncio.wait_for(remaining)`.
   - Khi timeout: yield `{"event": "error", "reason": "timeout", "detail": ...}` rồi `aclose()` generator con.
   - Chat SSE (`src/api/routers/chat.py:62-68`) forward event error như bình thường.

4. Make tool policy less numeric-only.
   - Current prompt prefers `quick_solve` for most known-file analysis.
   - For schema/explanation questions, allow `profile_file`-only answers.

5. Sandbox script filename race (defer).
   - `src/tools/sandbox.py:135,169` viết `_agent_code.py` cố định per session.
   - Race chỉ xảy ra nếu có concurrent execute cùng session_id (chưa có: chat serialize qua checkpointer, batch loop tuần tự).
   - Fix khi trigger: `_agent_code_{uuid.uuid4().hex[:8]}.py` trong `run_python_local` / `run_python_in_docker`.
   - Trigger dự kiến: `/api/batch` chạy `asyncio.gather` (Step 10), hoặc UI multi-tab.

6. Improve source tracking.
   - Current `quick_solve` returns compact context/source candidates but does not require generated code to emit a structured `source_info` payload yet.
   - Future improvement: require source file, columns, and matched row labels for derived/comparison questions.

---

## Current Open Work

Priority order:

1. **P0: Full 20 current-revision eval**
   - Required before treating the refactor as submission-ready.

2. **P1: Unified retrieval contract** ⚠️ Chat done, batch còn pre-seed
   - Chat đã fuse multi-query + HyDE qua RRF (`src/api/deps.py`, `src/rag/retriever/rrf.py:19`).
   - Batch vẫn pre-retrieve ngoài graph; quyết định inline vào graph hay đổi thành `candidate_hints` để sau khi có data thật.

3. **P1: Source tracking / result provenance**
   - Require `source_info` for PandasSolver outputs once false-reject risk is understood.

4. **P1: `/api/batch` endpoint**
   - Not started.
   - Defer if local catalog vs Postgres raw catalog is not decided.

5. **P2: Future RAG/DB catalog design**
   - Wait for real contest data shape.
   - Prefer Postgres raw/profile catalog as source-of-truth, with pgvector chunks as derived indexes.

6. **P2: Nested config**
   - Not started; useful cleanup, not a blocker.

7. **P2: Stream outer timeout** ✅ Done
   - Deadline-per-iteration wrapper trong `stream()`, config `agent_stream_timeout_seconds=180`.

---

## Step 13 — Profiler Robustness ⚠️ Partial

Gold corpus + regression suite added:

- `test_data/tricky/` chứa 20 mock file (CSV + XLSX) đại diện các pattern khó gặp trong dữ liệu VN (BOM, semicolon/tab delim, VN numeric `1.234.567,89`, dup headers, multi-header, EAV, multi-table, subtotals, merged cells, preamble title, date variants, leading-zero IDs, mixed dtype, formula errors, CP1258, trailing empty, multi-sheet, long text). Mỗi file có `.expected.md` mô tả pattern + bug hiện tại.
- `tests/unit/tools/test_profiler_corpus.py` = 1 smoke test parametrized + 20 property test. Bug đã biết mark `xfail`, safety net cho refactor sau này.

Fixes đã làm (3 P0):

- **L89 dedupe headers** (`_dedupe_names` static helper) — chặn crash `'DataFrame' object has no attribute 'str'` khi header có tên trùng. Unlock 04 (dup CSV), 05 smoke (multi-header xlsx), 10 smoke (preamble title).
- **L24 sniff encoding + delimiter** — thêm `_sniff_encoding` (BOM → utf-8 → charset_normalizer → cp1252 fallback) + `_sniff_delimiter` (csv.Sniffer với `,;\t|`), pass vào `pd.read_csv(engine="python")`. Unlock 02 (semicolon), 16 (tab).
- **L222-230 leading-zero guard** — check regex `^0\d+$` ratio > 50% trước khi ép numeric → giữ dtype=string cho phone / mã số thuế / ZIP. Unlock 12.

Baseline: `pytest tests/unit/tools/test_profiler_corpus.py` → `37 passed, 3 xfailed`.

Backlog (3 xfail còn) — không phải P0, chỉ làm khi có user cần thực sự:

1. **05 multi-header parent-child join** — hiện chỉ fix crash, chưa merge parent header ("Q1", "Q2") vào child. Cần đọc N header row đầu, forward-fill NaN theo hàng ngang, concat theo `_`. Chạm `_detect_header_row` + logic build columns L87-90.
2. **06 EAV heuristic dense** — hiện `col0_nan_ratio > 0.3` bỏ sót EAV mà key col không null. Cần thêm signal: `col1_nunique < 15 AND col2_high_cardinality` là đủ. Chạm `_detect_format` L182-196.
3. **10 preamble title skip** — hiện title row 1-cell được pick làm header. Rule "row có ≤2 non-null cell trong 5 col đầu → skip khi search header". Chạm `_detect_header_row` L141-180.

Non-goals (đã cân nhắc và bỏ):

- 4-layer refactor (Reading/Structure/Stats/Shape). Profiler 320 dòng, 1 file, đã có test bao — split giờ = churn không kèm feature. Chỉ làm khi (a) muốn swap engine sang polars/duckdb, hoặc (b) cần thêm ≥5 pattern mới.
- Bỏ profiler custom, dùng ydata-profiling / pandas-profiling — quá nặng cho use case JSON-per-sheet + VN sniff.

---

## Step 14 — Deterministic Orchestrator + PandasSolver Sub-graph ✅ (2026-07-24)

Refactor lớn nhất từ khi bắt đầu: thay ReAct loop `agent ⇄ tools` bằng orchestrator deterministic + compiled sub-graph riêng cho code-generation.

### Orchestrator mới (`src/agents/tabular_agent/graph.py`)

```
intent
  ├─analysis→ rewrite → retrieval → verify_coverage
  │                                     ├─solve→ format_answer → END
  │                                     └─no_files→ END
  └─chitchat→ chitchat → END
```

- Không tool. LLM chỉ nằm trong node.
- Route bằng hàm Python thuần: `route_after_intent`, `route_after_verify_coverage`, `route_after_validate_result`.
- `verify_coverage` short-circuit sang `no_files` khi retrieval rỗng.

### PandasSolver sub-graph (`src/agents/tabular_agent/pandas_solver/`)

```
profile_and_ground → codegen → validate_code → execute_code → validate_result
                        ↑                                            │
                        └────── retry (max 2, khi có error) ─────────┘
```

Package layout:

- `agent.py` — `PandasSolver(BaseAgent)`, dùng `get_codegen_llm()` (low-temp) riêng cho codegen.
- `graph.py` — `build_solve_graph(model, profile_cache, max_retries=2)`.
- `node.py` — 5 node: `profile_and_ground`, `codegen`, `validate_code`, `execute_code`, `validate_result`.
- `state.py` — `SolveState` TypedDict (`question`, `tables`, `code`, `attempt`, `error`, `result`, `debug`, ...).
- `prompt.py` — `get_codegen_system(schema_mode)` inject `GENERAL_DATA_RULES` (+ optional BCTC).
- `helpers/` — 4 helper module (KHÔNG phải `@tool`, chỉ là async function):
  - `profile.py::profile_file_core` (content-hash cache)
  - `grounding.py` — build compact schema context.
  - `guards.py::guard_result` — lift `result` + trimmed stdout (`evidence`); reject None/NaN/Inf/non-zero exit.
  - `validation.py` — AST whitelist import + scoped `read_csv` path + require `result`.

### Xoá

- Toàn bộ `src/agents/tabular_agent/tools/` (registry, profile, search, quick_solve, execute_guard).
- Node cũ: `make_agent_node`, `make_tools_node`, `make_self_correct_node`, `make_force_tool_node`.
- State field: `attempt`, `tool_guard_count` (chuyển vào `SolveState`).
- Prompt: `TOOL_POLICY`, `BASE_AGENT_PROMPT`, `BASE_CODEGEN_RULES`, `SELF_CORRECT_PROMPT`, `get_agent_prompt`, `get_codegen_rules`, `get_prompt`.
- Test: `tests/unit/tools/test_quick_solve.py`.

### Thêm/Sửa orchestrator

- `agent.py`: instantiate `PandasSolver`, truyền `tools=[]` cho `BaseAgent`, inject `session_id` vào graph inputs.
- `node.py`: thêm `make_chitchat_node`, `verify_coverage_node`, `make_no_files_node`, `make_solve_node`, `make_format_answer_node`.
- `prompt.py`: thêm `FORMAT_ANSWER_PROMPT`, `NO_FILES_ANSWER`, `SOLVE_FAILED_ANSWER`, `CHITCHAT_SYSTEM_PROMPT`.

### Verification

- `pytest tests -q --ignore=tests/live` → **87 passed, 3 xfailed** (unit + integration + api).
- `pytest tests/live/test_endpoints_live.py` (server thật, 15 câu incl. header offset, subtotal rows, aggregate+filter) → **15 passed**.

### Tradeoff

- **Được**: mọi LLM call là node LangGraph → stream + trace + checkpoint được. Retry đúng, không double. Prompt orchestrator ngắn (không bind tool schema). Sub-graph reusable.
- **Mất**: kém linh hoạt cho câu hỏi ngoài scope (không có ReAct loop). Fallback qua `chitchat` branch.

---

## Deferred

### msgpack allowlist for checkpointer (LangGraph ≥1.x)

- **Symptom**: multi-turn chat logs warning
  `Deserializing unregistered type schemas.retrieval.RetrievedTable from checkpoint. This will be blocked in a future version.`
- **Cause**: `TabularState.retrieved_files` holds Pydantic `RetrievedTable`; LangGraph's default `JsonPlusSerializer` allowlist doesn't include it.
- **Fix (when needed)**: build a shared `make_serde()` helper returning
  `JsonPlusSerializer(allowed_msgpack_modules=[('schemas.retrieval', 'RetrievedTable')])`
  and pass to `MemorySaver(serde=...)` in `cli.py` and to `AsyncSqliteSaver(conn, serde=...)`
  in `src/api/server.py` (needs manual conn open instead of `from_conn_string`).
- **Urgency**: low. Currently a soft-deprecation warning with permissive default; won't break until LangGraph ships strict enforcement. Pin `langgraph<2` if fix isn't in yet at upgrade time.

### OrchestrationOutput cross-field validator

- **Symptom**: potential drift when LLM returns `action="chitchat"` but still fills `rewritten_query` / `hyde` / `multi_queries` (or vice versa). Currently prompt tells the model to leave them empty per action, but there's no runtime enforcement.
- **Fix (when measurable)**: add Pydantic `@model_validator(mode="after")` on `OrchestrationOutput` that clears retrieval fields when `action != "retrieve_new"` and clears `direct_answer` when action requires data. Alternative: discriminated union with per-action sub-schemas (`Field(discriminator="action")`).
- **Urgency**: low. Prompt currently handles this; only worth adding if metrics show LLM ignoring the rule frequently. Do not preemptively split orchestrate into intent + rewrite + hyde nodes — see architecture note below.

### Note on architecture direction

- Do NOT split `orchestrate` into separate intent / rewrite / hyde nodes. Reference project `techainer-agent-base/src/agents/mobi_tutor` uses sub-graphs for **domain separation** (exercise vs book), not for pipeline-stage separation; their intent+routing is still one structured-output call, same as our orchestrate.
- If orchestrate prompt overload becomes a measured problem, the correct split is **conditional cascade**: `classify_action` (cheap model, action + resolved_question) → conditional edge → `plan_retrieval` (only when `action=retrieve_new`, generates rewritten_query + multi_queries + hyde). Not stage-based split.

---

## Decisions

- ✅ Active `src` uses graph + `PandasSolver` sub-graph (không còn `quick_solve` tool).
- ✅ `src_legacy/` remains untouched.
- ✅ Prompt should stay general-first with optional domain rules.
- ✅ BCTC fixes should come from retrieval/profile/context, not hard-coded prompt hacks.
- ✅ Keep retry caps; do not add unbounded retries.
- ⚠️ Batch and chat both use the graph. Chat retrieval nay đã multi-query + HyDE + RRF; batch vẫn pre-seed hybrid results (chưa fully unified).
