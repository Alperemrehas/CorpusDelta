import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from corpusdelta.api.routes import comparisons as comparison_routes
from corpusdelta.db.session import SessionLocal
from corpusdelta.models.document import Document, DocumentStatus

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def require_integration_environment() -> None:
    if os.getenv("RUN_INTEGRATION_TESTS") != "1":
        pytest.skip("Set RUN_INTEGRATION_TESTS=1 to run database integration tests")


@pytest.fixture
def temporal_documents() -> tuple[uuid.UUID, uuid.UUID]:
    document_ids = (uuid.uuid4(), uuid.uuid4())
    with SessionLocal.begin() as session:
        for document_id, year in zip(document_ids, (2025, 2026), strict=True):
            session.add(
                Document(
                    id=document_id,
                    title=f"Fixture {year}",
                    family_key="temporal_fixture",
                    year=year,
                    status=DocumentStatus.READY.value,
                    original_filename=f"fixture-{year}.pdf",
                    content_type="application/pdf",
                    file_size_bytes=10,
                    sha256=uuid.uuid4().hex + uuid.uuid4().hex,
                    source_path=f"{document_id}/source.pdf",
                    extracted_metadata={},
                )
            )
    yield document_ids
    with SessionLocal.begin() as session:
        for document in session.scalars(select(Document).where(Document.id.in_(document_ids))):
            session.delete(document)


def test_reversed_request_reuses_snapshot_identity(
    client: TestClient,
    temporal_documents: tuple[uuid.UUID, uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(comparison_routes, "enqueue_comparison", lambda *_: True)
    older, newer = temporal_documents
    first = client.post(
        "/api/comparisons",
        json={"document_a_id": str(newer), "document_b_id": str(older)},
    )
    second = client.post(
        "/api/comparisons",
        json={"document_a_id": str(older), "document_b_id": str(newer)},
    )
    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["source_document_id"] == str(older)


def test_rejects_same_year_and_cross_family(client: TestClient) -> None:
    ids = (uuid.uuid4(), uuid.uuid4(), uuid.uuid4())
    with SessionLocal.begin() as session:
        for document_id, family, year in (
            (ids[0], "one", 2026),
            (ids[1], "one", 2026),
            (ids[2], "two", 2025),
        ):
            session.add(
                Document(
                    id=document_id,
                    title="Fixture",
                    family_key=family,
                    year=year,
                    status="READY",
                    original_filename="fixture.pdf",
                    content_type="application/pdf",
                    file_size_bytes=10,
                    sha256=uuid.uuid4().hex + uuid.uuid4().hex,
                    source_path=f"{document_id}/source.pdf",
                    extracted_metadata={},
                )
            )
    try:
        assert (
            client.post(
                "/api/comparisons",
                json={"document_a_id": str(ids[0]), "document_b_id": str(ids[1])},
            ).status_code
            == 409
        )
        assert (
            client.post(
                "/api/comparisons",
                json={"document_a_id": str(ids[0]), "document_b_id": str(ids[2])},
            ).status_code
            == 409
        )
    finally:
        with SessionLocal.begin() as session:
            for document in session.scalars(select(Document).where(Document.id.in_(ids))):
                session.delete(document)
