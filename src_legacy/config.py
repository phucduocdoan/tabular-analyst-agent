from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    google_api_key: str
    gemini_model: str = "gemini-2.5-pro"

    # local: run generated Python with the current interpreter (prototype only)
    # docker: run generated Python in an isolated container
    execution_backend: Literal["local", "docker"] = "local"
    sandbox_image: str = "data-chat-sandbox:latest"
    execution_timeout_seconds: int = 25
    max_output_chars: int = 20_000

    max_upload_mb: int = 30
    workspace_root: Path = Path("workspaces")

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
settings.workspace_root.mkdir(parents=True, exist_ok=True)
