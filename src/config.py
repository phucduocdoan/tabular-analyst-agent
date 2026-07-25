from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # === LLM ===
    llm_backend: Literal["gemini", "vllm"] = "gemini"
    gemini_model: str = "gemini-2.5-flash"
    vllm_base_url: str = "http://localhost:8989/v1"
    vllm_model: str = "Qwen/Qwen2.5-7B-Instruct"
    vllm_codegen_model: str = ""  # optional override; empty → falls back to vllm_model

    # === Embedding ===
    embedding_model: str = "bkai-foundation-models/vietnamese-bi-encoder"
    embedding_device: str = "cpu"

    # === Database ===
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5440/csvdb"

    # === RAG ===
    schema_mode: Literal["bctc", "general"] = "general"
    retriever_backend: Literal["local", "paradedb"] = "paradedb"
    retrieval_top_k: int = 5
    retrieval_fallback_max_files: int = 5

    # === Sandbox ===
    execution_backend: Literal["local", "docker"] = "local"
    sandbox_image: str = "data-chat-sandbox:latest"
    execution_timeout_seconds: int = 25
    max_output_chars: int = 20_000

    # === Uploads / Workspace ===
    max_upload_mb: int = 30
    workspace_root: Path = Path("workspaces")

    # === Graph execution limits ===
    graph_recursion_limit: int = 50            # LangGraph max node visits per run
    max_attempts: int = 10                     # execute_python retries before END
    pandas_solver_max_retries: int = 2         # PandasSolver code retry budget (legacy)
    repl_max_steps: int = 10                   # REPL loop max run_code calls
    agent_run_timeout_seconds: int = 180       # hard cap on TabularAgent.run()
    agent_stream_timeout_seconds: int = 180    # hard cap on TabularAgent.stream() total wall time

    # === Prompt memory compaction ===
    max_prompt_turns: int = 10
    max_tool_message_chars: int = 2_000
    max_execute_python_stdout_chars: int = 4_000

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
settings.workspace_root.mkdir(parents=True, exist_ok=True)
