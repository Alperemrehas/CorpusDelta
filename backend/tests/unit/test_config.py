import pytest
from pydantic import ValidationError

from corpusdelta.core.config import Settings


def test_settings_load_required_values() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://user:pass@db/app",
        celery_broker_url="redis://redis:6379/0",
        celery_result_backend="redis://redis:6379/1",
        ollama_base_url="http://host.docker.internal:11434",
        document_storage_root="/data/documents",
        max_upload_bytes=1024,
        upload_stream_chunk_bytes=128,
        chunk_tokenizer_model="google/embeddinggemma-300m",
        chunk_max_tokens=1536,
        hf_home="/cache/huggingface",
        celery_ingestion_max_retries=3,
        celery_ingestion_retry_backoff_seconds=30,
    )

    assert settings.database_url.endswith("/app")
    assert settings.ollama_base_url.endswith(":11434")
    assert settings.log_level == "INFO"


def test_missing_required_settings_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "DATABASE_URL",
        "CELERY_BROKER_URL",
        "CELERY_RESULT_BACKEND",
        "OLLAMA_BASE_URL",
        "DOCUMENT_STORAGE_ROOT",
        "MAX_UPLOAD_BYTES",
        "UPLOAD_STREAM_CHUNK_BYTES",
        "CHUNK_TOKENIZER_MODEL",
        "CHUNK_MAX_TOKENS",
        "HF_HOME",
        "CELERY_INGESTION_MAX_RETRIES",
        "CELERY_INGESTION_RETRY_BACKOFF_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_analysis_settings_defaults_and_validation() -> None:
    settings = Settings()

    assert settings.ollama_analysis_model == "gpt-oss:20b"
    assert settings.auto_interpret_comparisons is True
    assert settings.analysis_temperature == 0
    assert settings.analysis_think_level == "medium"
    assert settings.analysis_context_window == 32768
    assert settings.celery_analysis_queue == "analysis"
    assert settings.analysis_worker_concurrency == 1
    assert settings.ask_max_analysis_rows == 250
    assert settings.ask_max_analysis_model_rows == 20
    assert settings.ask_max_analysis_key_changes_per_metric == 5


def test_analysis_think_level_rejects_unknown_value() -> None:
    with pytest.raises(ValidationError, match="ANALYSIS_THINK_LEVEL"):
        Settings(analysis_think_level="extreme")
