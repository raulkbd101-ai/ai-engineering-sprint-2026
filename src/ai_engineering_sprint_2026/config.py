from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    checkpoint_backend: str = "sqlite"
    checkpoint_sqlite_path: str = "data/checkpoints.sqlite"
    checkpoint_postgres_uri: str = ""
    qdrant_url: str = "http://localhost:6333"
    auth_tokens: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://us.cloud.langfuse.com"


def get_settings() -> Settings:
    return Settings()