from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings, read from environment variables prefixed with AQAS_."""

    model_config = SettingsConfigDict(env_prefix="AQAS_", env_file=".env", extra="ignore")

    # SQLite keeps single-user local installs dependency-free; set a
    # postgresql+psycopg:// URL to use PostgreSQL instead.
    database_url: str = "sqlite:///./aqas.db"

    # AI features are off unless explicitly enabled and given an API key,
    # so institutions can guarantee no data leaves the machine.
    ai_enabled: bool = False
    anthropic_api_key: str | None = None

    # Original uploaded files are kept here so later features (PDF view,
    # re-extraction) can use them.
    storage_dir: Path = Path("./storage")
    max_upload_mb: int = 50

    cors_origins: list[str] = ["http://localhost:5173"]

    @property
    def ai_available(self) -> bool:
        return self.ai_enabled and bool(self.anthropic_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
