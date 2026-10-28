import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException, UploadFile

from corpusdelta.api.routes import documents as document_routes
from corpusdelta.api.routes.documents import (
    delete_failed_document,
    get_document,
    normalize_family_key,
    validate_upload_metadata,
)
from corpusdelta.models.document import Document, DocumentStatus
from corpusdelta.repositories.documents import DocumentRepository


def make_document(status: DocumentStatus = DocumentStatus.UPLOADED) -> Document:
    now = datetime.now(UTC)
    return Document(
        id=uuid.uuid4(),
        title="Report",
        family_key="report_a",
        year=2026,
        status=status.value,
        original_filename="report.pdf",
        content_type="application/pdf",
        file_size_bytes=100,
        sha256="a" * 64,
        source_path="id/source.pdf",
        extracted_metadata={},
        created_at=now,
        updated_at=now,
    )


def test_family_key_normalization() -> None:
    assert normalize_family_key(" Report_A ") == "report_a"
    with pytest.raises(ValueError):
        normalize_family_key("report-a")


def test_upload_metadata_validation() -> None:
    upload = UploadFile(
        filename="report.pdf", file=Mock(), headers={"content-type": "application/pdf"}
    )
    assert validate_upload_metadata(upload, " Report ", "REPORT_A", 2026) == (
        "Report",
        "report_a",
    )


def test_processing_and_terminal_timestamps() -> None:
    repository = DocumentRepository(Mock())
    document = make_document()

    repository.mark_processing(document, uuid.uuid4())
    assert document.status == "PROCESSING"
    assert document.processing_started_at is not None
    assert document.processing_completed_at is None

    repository.mark_ready(document)
    assert document.status == "READY"
    assert document.processing_completed_at is not None


def test_manual_retry_clears_terminal_fields() -> None:
    repository = DocumentRepository(Mock())
    document = make_document(DocumentStatus.FAILED)
    document.error_message = "failure"
    document.processing_started_at = datetime.now(UTC)
    document.processing_completed_at = datetime.now(UTC)

    repository.reset_for_retry(document)

    assert document.status == "UPLOADED"
    assert document.error_message is None
    assert document.processing_started_at is None
    assert document.processing_completed_at is None


@pytest.mark.parametrize(
    ("status", "error_message"),
    [
        (DocumentStatus.READY, None),
        (DocumentStatus.FAILED, "Generic processing failure"),
    ],
)
def test_document_detail_serializes_error_message_once(
    monkeypatch: pytest.MonkeyPatch,
    status: DocumentStatus,
    error_message: str | None,
) -> None:
    document = make_document(status)
    document.error_message = error_message
    document.embedding_status = "READY"
    counts = SimpleNamespace(sections=3, tables=2, chunks=5)
    monkeypatch.setattr(
        document_routes,
        "DocumentRepository",
        lambda _session: SimpleNamespace(
            get=lambda _document_id: document,
            counts=lambda _document_id: counts,
        ),
    )

    detail = get_document(document.id, Mock())

    assert detail.id == document.id
    assert detail.status == status.value
    assert detail.error_message == error_message
    assert (detail.section_count, detail.table_count, detail.chunk_count) == (3, 2, 5)


def test_failed_document_can_be_removed(monkeypatch: pytest.MonkeyPatch) -> None:
    document = make_document(DocumentStatus.FAILED)
    session = Mock()
    storage = Mock()
    monkeypatch.setattr(
        document_routes,
        "DocumentRepository",
        lambda _session: SimpleNamespace(get=lambda _document_id: document),
    )
    monkeypatch.setattr(
        document_routes,
        "get_settings",
        lambda: SimpleNamespace(
            document_storage_root="/tmp/documents",
            max_upload_bytes=100,
            upload_stream_chunk_bytes=10,
        ),
    )
    monkeypatch.setattr(document_routes, "DocumentStorage", lambda **_kwargs: storage)

    response = delete_failed_document(document.id, session)

    assert response.status_code == 204
    session.delete.assert_called_once_with(document)
    session.commit.assert_called_once_with()
    storage.remove_document.assert_called_once_with(document.id)


def test_nonfailed_document_cannot_be_removed(monkeypatch: pytest.MonkeyPatch) -> None:
    document = make_document(DocumentStatus.READY)
    session = Mock()
    monkeypatch.setattr(
        document_routes,
        "DocumentRepository",
        lambda _session: SimpleNamespace(get=lambda _document_id: document),
    )

    with pytest.raises(HTTPException, match="Only failed documents can be removed") as error:
        delete_failed_document(document.id, session)

    assert error.value.status_code == 409
    session.delete.assert_not_called()
