from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    database_url: str = Field(min_length=1)
    celery_broker_url: str = Field(min_length=1)
    celery_result_backend: str = Field(min_length=1)
    ollama_base_url: str = Field(min_length=1)
    log_level: str = "INFO"
    document_storage_root: str = Field(min_length=1)
    max_upload_bytes: int = Field(gt=0)
    upload_stream_chunk_bytes: int = Field(gt=0)
    chunk_tokenizer_model: str = Field(min_length=1)
    chunk_max_tokens: int = Field(gt=0)
    hf_home: str = Field(min_length=1)
    celery_ingestion_max_retries: int = Field(ge=0)
    celery_ingestion_retry_backoff_seconds: int = Field(gt=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
