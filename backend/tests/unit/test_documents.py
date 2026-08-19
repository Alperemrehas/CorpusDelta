import uuid
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from fastapi import UploadFile

from corpusdelta.api.routes.documents import normalize_family_key, validate_upload_metadata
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
