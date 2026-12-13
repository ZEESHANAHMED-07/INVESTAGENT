from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    google_api_key: str
    gemini_model: str = "gemini-3.5-flash-lite"
    llm_timeout_seconds: int = 30
    llm_max_retries: int = 2
    startup_check: bool = True
    mcp_api_key: str = ""
    mcp_server_url: str = "http://127.0.0.1:8001/mcp"
    embedding_model: str = "gemini-embedding-001"
    rag_db_path: str = "data/rag.sqlite"
    rag_max_file_bytes: int = 10 * 1024 * 1024
    rag_max_pages: int = 200
    rag_min_similarity: float = 0.35
    rag_relative_margin: float = 0.05
    database_url: str = ""
    db_pool_min_size: int = 1
    db_pool_max_size: int = 10
    rate_limit_window_seconds: int = 60
    rate_limit_research_per_window: int = 10
    rate_limit_upload_per_window: int = 10
    rate_limit_search_per_window: int = 30
    daily_research_quota: int = 50
    daily_upload_quota: int = 20
    environment: str = "development"
    frontend_origin: str = "http://localhost:3000"

    model_config = SettingsConfigDict(env_file=".env")

    @field_validator("rag_db_path", mode="after")
    @classmethod
    def _anchor_rag_db_path(cls, value: str) -> str:
        if value == ":memory:":
            return value
        path = Path(value)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return str(path.resolve())


settings = Settings()