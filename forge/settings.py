"""Process configuration loaded from environment variables."""

from functools import lru_cache

from pydantic import Field, PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings shared by Forge process entrypoints."""

    model_config = SettingsConfigDict(
        env_prefix="FORGE_",
        env_file=".env",
        extra="ignore",
    )

    environment: str = "development"
    log_level: str = "INFO"
    database_url: PostgresDsn = Field(
        default_factory=lambda: PostgresDsn("postgresql+asyncpg://forge:forge@localhost:5432/forge")
    )
    database_pool_min_size: int = Field(default=1, ge=0)
    database_pool_max_size: int = Field(default=10, ge=1, le=100)
    database_pool_acquire_timeout_seconds: float = Field(default=5, gt=0, le=60)
    database_command_timeout_seconds: float = Field(default=5, gt=0, le=60)
    api_host: str = "0.0.0.0"  # noqa: S104 - container processes must listen on all interfaces
    api_port: int = Field(default=8000, ge=1, le=65535)
    worker_handler_modules: str = ""
    worker_max_concurrency: int = Field(default=10, ge=1, le=1000)
    worker_poll_interval_seconds: float = Field(default=0.1, gt=0, le=60)
    worker_heartbeat_interval_seconds: float = Field(default=5, gt=0, le=300)
    worker_lease_seconds: int = Field(default=30, ge=1, le=3600)
    worker_lease_renewal_interval_seconds: float = Field(default=10, gt=0, le=300)
    scheduler_poll_interval_seconds: float = Field(default=1, gt=0, le=60)
    scheduler_recovery_batch_size: int = Field(default=100, ge=1, le=1000)
    openai_model: str = "gpt-4o-mini"
    openai_timeout_seconds: float = Field(default=30, gt=0, le=120)
    openai_max_retries: int = Field(default=2, ge=0, le=10)
    openai_max_context_characters: int = Field(default=100_000, ge=1, le=1_000_000)
    otel_exporter_otlp_endpoint: str | None = None
    metrics_enabled: bool = False
    metrics_host: str = "0.0.0.0"  # noqa: S104 - container scrape endpoint
    metrics_port: int = Field(default=9000, ge=1, le=65535)


@lru_cache
def get_settings() -> Settings:
    return Settings()
