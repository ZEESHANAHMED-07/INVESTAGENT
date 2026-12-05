from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    google_api_key: str
    gemini_model: str = "gemini-3.5-flash-lite"
    llm_timeout_seconds: int = 30
    llm_max_retries: int = 2
    startup_check: bool = True

    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()