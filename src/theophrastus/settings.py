"""Configuration, read from `THEOPHRASTUS_*` environment variables."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="THEOPHRASTUS_")

    data_dir: Path = Path.home() / ".local" / "share" / "theophrastus"
    host: str = "127.0.0.1"
    port: int = 8080
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "[::1]"]

    model_provider: Literal["ollama", "openai"] = "ollama"
    model_url: str = "http://localhost:11434"
    model_name: str = "qwen3.6:27b"
    model_api_key: SecretStr = SecretStr("")
    model_context: int = Field(default=32768, ge=4096)
    model_thinking: bool | None = None
    model_timeout: int = Field(default=1800, gt=0)

    properties: int = Field(default=8, gt=0)
    attempts: int = Field(default=5, gt=0)
    concurrent_runs: int = Field(default=1, gt=0)

    engine_timeout: int = Field(default=300, gt=0)
    sandbox_memory: str = "4g"
    sandbox_cpus: float = Field(default=2, gt=0)
    sandbox_concurrency: int = Field(default=2, gt=0)
    sandbox_runtime: str = ""
