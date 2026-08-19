import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from corpusdelta.api.routes import documents as document_routes
from corpusdelta.core.config import get_settings
from corpusdelta.db.session import SessionLocal, engine
from corpusdelta.models.document import Document, DocumentStatus
from corpusdelta.repositories.embeddings import EmbeddingRepository
from corpusdelta.services.embeddings import EmbeddingBatch, ResolvedModel
from corpusdelta.services.extraction import (
    ExtractedChunk,
    ExtractedSection,
    ParsedDocument,
)
from corpusdelta.services.indexing import DocumentEmbeddingService
from corpusdelta.services.ingestion import IngestionService

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def require_integration_environment() -> None:
    if os.getenv("RUN_INTEGRATION_TESTS") != "1":
        pytest.skip("Set RUN_INTEGRATION_TESTS=1 to run database integration tests")


@pytest.fixture(autouse=True)
def clean_documents() -> None:
    with SessionLocal() as session:
        existing_ids = set(session.scalars(select(Document.id)))
    yield
    with SessionLocal.begin() as session:
        for document in session.scalars(select(Document).where(Document.id.not_in(existing_ids))):
            session.delete(document)


def test_migration_created_ingestion_schema() -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {
        "documents",
        "document_sections",
        "document_tables",
        "document_chunks",
        "chunk_embeddings",
        "comparisons",
        "comparison_items",
        "comparison_evidence",
    } <= tables
    indexes = {index["name"] for index in inspector.get_indexes("documents")}
    assert "uq_documents_active_content" in indexes


def test_upload_persists_file_and_enqueues(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings().model_copy(update={"document_storage_root": str(tmp_path)})
    monkeypatch.setattr(document_routes, "get_settings", lambda: settings)
    monkeypatch.setattr(
        document_routes.celery_app,
        "send_task",
        lambda *args, **kwargs: SimpleNamespace(id="task-1"),
    )

    response = client.post(
        "/api/documents",
        data={"title": "Report A 2026", "family_key": "REPORT_A", "year": "2026"},
        files={"file": ("report.pdf", b"%PDF-1.7\ntest", "application/pdf")},
    )

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "UPLOADED"
    assert body["family_key"] == "report_a"
    assert (tmp_path / body["id"] / "source.pdf").exists()
    listed = client.get("/api/documents").json()
    assert any(item["id"] == body["id"] for item in listed["items"])
    assert client.get(f"/api/documents/{body['id']}/status").status_code == 200


class FakeParser:
    def parse(self, document_id: uuid.UUID, title: str, source_path: str) -> ParsedDocument:
        section_id = uuid.uuid4()
        return ParsedDocument(
            page_count=2,
            metadata={"tokenizer_model": "google/embeddinggemma-300m", "chunk_max_tokens": 1536},
            docling_relative_path=f"{document_id}/docling.json",
            sections=[ExtractedSection(id=section_id, ordinal=0, title=title, level=0)],
            tables=[],
            chunks=[
                ExtractedChunk(
                    ordinal=0,
                    raw_text="content",
                    contextualized_text=f"{title}\ncontent",
                    token_count=2,
                    headings=[title],
                    captions=[],
                    page_numbers=[1],
                    doc_item_refs=["#/texts/0"],
                    section_id=section_id,
                )
            ],
        )


def test_fake_parser_pipeline_reaches_ready(tmp_path: Path) -> None:
    document_id = uuid.uuid4()
    with SessionLocal.begin() as session:
        session.add(
            Document(
                id=document_id,
                title="Report",
                family_key="report",
                year=2026,
                status=DocumentStatus.UPLOADED.value,
                original_filename="report.pdf",
                content_type="application/pdf",
                file_size_bytes=10,
                sha256=uuid.uuid4().hex + uuid.uuid4().hex,
                source_path=f"{document_id}/source.pdf",
                extracted_metadata={},
            )
        )

    settings = get_settings().model_copy(update={"document_storage_root": str(tmp_path)})
    IngestionService(engine, SessionLocal, settings, parser=FakeParser()).process(document_id)

    with SessionLocal() as session:
        document = session.get(Document, document_id)
        assert document is not None
        assert document.status == "READY"
        assert document.processing_completed_at is not None
        assert len(document.sections) == 1
        assert len(document.chunks) == 1


class FakeEmbeddingClient:
    model = ResolvedModel("embeddinggemma", "embeddinggemma:latest", "a" * 64)

    def resolve_model(self) -> ResolvedModel:
        return self.model

    def embed(self, texts: list[str], *, model: ResolvedModel) -> EmbeddingBatch:
        assert texts[0].startswith("title: Report | text:")
        return EmbeddingBatch(model=model, embeddings=[[1.0] + [0.0] * 767 for _ in texts])


def test_fake_embedding_pipeline_reaches_ready(tmp_path: Path) -> None:
    document_id = uuid.uuid4()
    with SessionLocal.begin() as session:
        session.add(
            Document(
                id=document_id,
                title="Report",
                family_key="report",
                year=2026,
                status=DocumentStatus.UPLOADED.value,
                original_filename="report.pdf",
                content_type="application/pdf",
                file_size_bytes=10,
                sha256=uuid.uuid4().hex + uuid.uuid4().hex,
                source_path=f"{document_id}/source.pdf",
                extracted_metadata={},
            )
        )
    settings = get_settings().model_copy(update={"document_storage_root": str(tmp_path)})
    IngestionService(engine, SessionLocal, settings, parser=FakeParser()).process(document_id)
    DocumentEmbeddingService(engine, SessionLocal, settings, client=FakeEmbeddingClient()).process(
        document_id
    )

    with SessionLocal() as session:
        document = session.get(Document, document_id)
        assert document is not None
        assert document.embedding_status == "READY"
        assert document.embedding_model_digest == "a" * 64
        assert (
            EmbeddingRepository(session).current_count(
                document_id,
                document.embedding_config_fingerprint or "",
                title=document.title,
                input_format_version=settings.embedding_input_format_version,
            )
            == 1
        )
        results = EmbeddingRepository(session).search(
            query_embedding=[1.0] + [0.0] * 767,
            config_fingerprint=document.embedding_config_fingerprint or "",
            input_format_version=settings.embedding_input_format_version,
            top_k=10,
            document_ids=[document_id],
            family_key="report",
            year=2026,
        )
        assert len(results) == 1
        assert results[0].document_id == document_id
        assert results[0].similarity == pytest.approx(1.0)

        document.title = "Changed title"
        session.commit()
        assert (
            EmbeddingRepository(session).current_count(
                document_id,
                document.embedding_config_fingerprint or "",
                title=document.title,
                input_format_version=settings.embedding_input_format_version,
            )
            == 0
        )
