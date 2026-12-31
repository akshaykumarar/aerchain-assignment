"""Application settings loaded from .env via Pydantic BaseSettings.

Secrets (DB_PASSWORD, OPENAI_API_KEY) are held in SecretStr so they are never
accidentally printed or serialized into logs or API responses.
"""

from __future__ import annotations

from pathlib import Path
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Environment-backed runtime configuration.

    Project `.env` takes precedence over inherited shell environment variables so
    stale global keys in the developer's shell never override repo credentials.
    """

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Prioritize init kwargs, then project `.env`, then process env."""
        return (init_settings, dotenv_settings, env_settings, file_secret_settings)

    # PostgreSQL configuration (mandatory source of truth)
    db_host: str = Field(..., alias="DB_HOST")
    db_port: int = Field(5432, alias="DB_PORT")
    db_name: str = Field(..., alias="DB_NAME")
    db_user: str = Field(..., alias="DB_USER")
    db_password: SecretStr = Field(..., alias="DB_PASSWORD")
    db_ssl_mode: str = Field("require", alias="DB_SSL_MODE")
    db_schema: str = Field("aerchain", alias="DB_SCHEMA")

    # OpenAI configuration (only approved AI provider)
    openai_api_key: SecretStr = Field(..., alias="OPENAI_API_KEY")
    openai_timeout_seconds: float = Field(120.0, alias="OPENAI_TIMEOUT_SECONDS")
    openai_max_retries: int = Field(2, alias="OPENAI_MAX_RETRIES")

    # Per-task model IDs — resolved dynamically against /v1/models if unset
    openai_model_extract: str | None = Field(None, alias="OPENAI_MODEL_EXTRACT")
    openai_model_vision: str | None = Field(None, alias="OPENAI_MODEL_VISION")
    openai_model_verify: str | None = Field(None, alias="OPENAI_MODEL_VERIFY")
    openai_model_copilot: str | None = Field(None, alias="OPENAI_MODEL_COPILOT")
    openai_model_analyst: str | None = Field(None, alias="OPENAI_MODEL_ANALYST")

    # RFx soft-deletion confirmation password (never exposed to frontend or logged)
    rfx_delete_password: SecretStr | None = Field(None, alias="RFX_DELETE_PASSWORD")

    # Streamlit QGenerator MCP integration (reuses OPENAI_API_KEY; never adds a second key)
    qgen_mcp_url: str = Field(
        "https://qgenerator-akshay.streamlit.app/~/+/_stcore/agent/mcp",
        alias="QGEN_MCP_URL",
    )
    qgen_mcp_timeout_seconds: float = Field(120.0, alias="QGEN_MCP_TIMEOUT_SECONDS")
    qgen_mcp_max_retries: int = Field(2, alias="QGEN_MCP_MAX_RETRIES")
    qgen_mcp_use_project_openai_key: bool = Field(
        False,
        alias="QGEN_MCP_USE_PROJECT_OPENAI_KEY",
    )
    qgen_mcp_allow_insecure_http: bool = Field(
        False,
        alias="QGEN_MCP_ALLOW_INSECURE_HTTP",
    )
    qgen_mcp_max_download_bytes: int = Field(
        50 * 1024 * 1024,
        alias="QGEN_MCP_MAX_DOWNLOAD_BYTES",
    )

    # Background worker & PostgreSQL queue system
    worker_enabled: bool = Field(True, alias="WORKER_ENABLED")
    worker_concurrency: int = Field(2, ge=1, le=8, alias="WORKER_CONCURRENCY")
    worker_poll_interval_seconds: float = Field(2.0, gt=0.1, le=60.0, alias="WORKER_POLL_INTERVAL_SECONDS")
    worker_stale_lease_seconds: int = Field(300, ge=30, le=3600, alias="WORKER_STALE_LEASE_SECONDS")

    # Optional server defaults
    cors_origins: str = Field("http://localhost:5173,http://127.0.0.1:5173", alias="CORS_ORIGINS")

    def pg_conninfo(self) -> dict[str, object]:
        """Return keyword args for psycopg.connect (never log the returned password)."""
        return {
            "host": self.db_host,
            "port": self.db_port,
            "dbname": self.db_name,
            "user": self.db_user,
            "password": self.db_password.get_secret_value(),
            "sslmode": self.db_ssl_mode,
        }


_settings_instance: Settings | None = None


def get_settings() -> Settings:
    """Return cached application settings instance."""
    global _settings_instance
    if _settings_instance is None:
        _settings_instance = Settings()
    return _settings_instance
