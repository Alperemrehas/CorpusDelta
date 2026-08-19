import os

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://test:test@localhost:5432/test")
os.environ.setdefault("CELERY_BROKER_URL", "redis://localhost:6379/0")
os.environ.setdefault("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")
os.environ.setdefault("OLLAMA_BASE_URL", "http://localhost:11434")
os.environ.setdefault("OLLAMA_EMBEDDING_MODEL", "embeddinggemma")
os.environ.setdefault("EMBEDDING_DIMENSION", "768")
os.environ.setdefault("EMBEDDING_BATCH_SIZE", "16")
os.environ.setdefault("EMBEDDING_CONNECT_TIMEOUT_SECONDS", "1")
os.environ.setdefault("EMBEDDING_READ_TIMEOUT_SECONDS", "5")
os.environ.setdefault("EMBEDDING_HTTP_MAX_RETRIES", "0")
os.environ.setdefault("EMBEDDING_HTTP_RETRY_BACKOFF_SECONDS", "0.01")
os.environ.setdefault("CELERY_EMBEDDING_MAX_RETRIES", "3")
os.environ.setdefault("CELERY_EMBEDDING_RETRY_BACKOFF_SECONDS", "1")
os.environ.setdefault("EMBEDDING_DOCUMENT_TEMPLATE", "title: {title} | text: {text}")
os.environ.setdefault("EMBEDDING_QUERY_TEMPLATE", "task: search result | query: {query}")
os.environ.setdefault("EMBEDDING_INPUT_FORMAT_VERSION", "1")
os.environ.setdefault("DOCUMENT_STORAGE_ROOT", "/tmp/corpusdelta-test-documents")
os.environ.setdefault("MAX_UPLOAD_BYTES", "10485760")
os.environ.setdefault("UPLOAD_STREAM_CHUNK_BYTES", "65536")
os.environ.setdefault("CHUNK_TOKENIZER_MODEL", "google/embeddinggemma-300m")
os.environ.setdefault("CHUNK_MAX_TOKENS", "1536")
os.environ.setdefault("HF_HOME", "/tmp/corpusdelta-test-hf")
os.environ.setdefault("CELERY_INGESTION_MAX_RETRIES", "3")
os.environ.setdefault("CELERY_INGESTION_RETRY_BACKOFF_SECONDS", "1")
os.environ.setdefault("COMPARISON_ALGORITHM_VERSION", "1")
os.environ.setdefault("SECTION_FUZZY_SIMILARITY_THRESHOLD", "0.82")
os.environ.setdefault("SECTION_SEMANTIC_SIMILARITY_THRESHOLD", "0.78")
os.environ.setdefault("SECTION_ALIGNMENT_AMBIGUITY_MARGIN", "0.05")
os.environ.setdefault("SECTION_POSITION_CHANGE_THRESHOLD", "0.15")
os.environ.setdefault("TABLE_HEADER_SIMILARITY_THRESHOLD", "0.80")
os.environ.setdefault("COMPARISON_SEMANTIC_TOP_K", "5")
os.environ.setdefault("CELERY_COMPARISON_MAX_RETRIES", "3")
os.environ.setdefault("CELERY_COMPARISON_RETRY_BACKOFF_SECONDS", "1")
os.environ.setdefault("OLLAMA_ANALYSIS_MODEL", "gpt-oss:20b")
os.environ.setdefault("AUTO_INTERPRET_COMPARISONS", "true")
os.environ.setdefault("ANALYSIS_CONNECT_TIMEOUT_SECONDS", "1")
os.environ.setdefault("ANALYSIS_READ_TIMEOUT_SECONDS", "5")
os.environ.setdefault("ANALYSIS_HTTP_MAX_RETRIES", "0")
os.environ.setdefault("ANALYSIS_HTTP_RETRY_BACKOFF_SECONDS", "0.01")
os.environ.setdefault("ANALYSIS_TEMPERATURE", "0")
os.environ.setdefault("ANALYSIS_THINK_LEVEL", "medium")
os.environ.setdefault("ANALYSIS_PROMPT_VERSION", "1")
os.environ.setdefault("ANALYSIS_SCHEMA_VERSION", "1")
os.environ.setdefault("ANALYSIS_PACKET_FORMAT_VERSION", "1")
os.environ.setdefault("ANALYSIS_SELECTION_VERSION", "1")
os.environ.setdefault("ANALYSIS_PACKET_MAX_CHARACTERS", "30000")
os.environ.setdefault("ANALYSIS_PACKET_MAX_EVIDENCE", "24")
os.environ.setdefault("ANALYSIS_PACKET_MAX_NUMERIC_CHANGES", "20")
os.environ.setdefault("ANALYSIS_MAX_PACKETS", "40")
os.environ.setdefault("ANALYSIS_PACKET_MAX_OUTPUT_TOKENS", "1800")
os.environ.setdefault("ANALYSIS_SYNTHESIS_MAX_OUTPUT_TOKENS", "2500")
os.environ.setdefault("ANALYSIS_REPAIR_ATTEMPTS", "1")
os.environ.setdefault("CELERY_ANALYSIS_QUEUE", "analysis")
os.environ.setdefault("ANALYSIS_WORKER_CONCURRENCY", "1")
os.environ.setdefault("CELERY_ANALYSIS_MAX_RETRIES", "3")
os.environ.setdefault("CELERY_ANALYSIS_RETRY_BACKOFF_SECONDS", "1")

from corpusdelta.main import create_app  # noqa: E402


@pytest.fixture
def client() -> TestClient:
    with TestClient(create_app()) as test_client:
        yield test_client
