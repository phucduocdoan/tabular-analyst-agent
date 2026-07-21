from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    vllm_base_url: str = "http://localhost:8000/v1"
    vllm_model: str = "Qwen/Qwen2.5-7B-Instruct"
    embedding_model: str = "bkai-foundation-models/vietnamese-bi-encoder"
    embedding_device: str = "cpu"

    execution_backend: Literal["local", "docker"] = "local"
    sandbox_image: str = "data-chat-sandbox:latest"
    execution_timeout_seconds: int = 25
    max_output_chars: int = 20_000

    max_upload_mb: int = 30
    workspace_root: Path = Path("workspaces")

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
settings.workspace_root.mkdir(parents=True, exist_ok=True)
