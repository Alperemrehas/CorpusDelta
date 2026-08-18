import pytest
from pydantic import ValidationError

from corpusdelta.core.config import Settings


def test_settings_load_required_values() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://user:pass@db/app",
        celery_broker_url="redis://redis:6379/0",
        celery_result_backend="redis://redis:6379/1",
        ollama_base_url="http://host.docker.internal:11434",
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
    ):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]
