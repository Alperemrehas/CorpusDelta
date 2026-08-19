import os

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://test:test@localhost:5432/test")
os.environ.setdefault("CELERY_BROKER_URL", "redis://localhost:6379/0")
os.environ.setdefault("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")
os.environ.setdefault("OLLAMA_BASE_URL", "http://localhost:11434")
os.environ.setdefault("DOCUMENT_STORAGE_ROOT", "/tmp/corpusdelta-test-documents")
os.environ.setdefault("MAX_UPLOAD_BYTES", "10485760")
os.environ.setdefault("UPLOAD_STREAM_CHUNK_BYTES", "65536")
os.environ.setdefault("CHUNK_TOKENIZER_MODEL", "google/embeddinggemma-300m")
os.environ.setdefault("CHUNK_MAX_TOKENS", "1536")
os.environ.setdefault("HF_HOME", "/tmp/corpusdelta-test-hf")
os.environ.setdefault("CELERY_INGESTION_MAX_RETRIES", "3")
os.environ.setdefault("CELERY_INGESTION_RETRY_BACKOFF_SECONDS", "1")

from corpusdelta.main import create_app  # noqa: E402


@pytest.fixture
def client() -> TestClient:
    with TestClient(create_app()) as test_client:
        yield test_client
