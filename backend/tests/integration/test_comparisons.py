import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from corpusdelta.api.routes import comparisons as comparison_routes
from corpusdelta.core.config import get_settings
from corpusdelta.db.session import SessionLocal
from corpusdelta.models.comparison import Comparison
from corpusdelta.models.document import Document, DocumentStatus, DocumentTable
from corpusdelta.worker.tasks import compare_temporal as task_module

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


@pytest.mark.parametrize("pattern", ["periods", "blank_rows"])
def test_comparison_persists_distinct_numeric_cells(
    client: TestClient,
    temporal_documents: tuple[uuid.UUID, uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
    pattern: str,
) -> None:
    monkeypatch.setattr(comparison_routes, "enqueue_comparison", lambda *_: True)
    settings = get_settings().model_copy(update={"auto_interpret_comparisons": False})
    monkeypatch.setattr(task_module, "get_settings", lambda: settings)
    source, target = temporal_documents
    if pattern == "periods":
        headers = [["Metric", "2022", "2023", "2024"], ["Metric", "FY 2024", "FY2023", "2025"]]
        rows = [
            [["Throughput", 1, 2, 3], ["Latency", 4, 5, 6]],
            [["Latency", 16, 15, 17], ["Throughput", 13, 12, 14]],
        ]
        expected = {
            ("throughput", "2023"): (2, 12),
            ("throughput", "2024"): (3, 13),
            ("latency", "2023"): (5, 15),
            ("latency", "2024"): (6, 16),
        }
    else:
        headers = [["Topic", "Page", "Count", "Count"], ["Topic", "Page", "Count", "Count"]]
        rows = [
            [["", 2], ["Summary", 4, 1, 2], [" ", 6], ["Measurements", 8], ["Conclusion", 10]],
            [[None, 3], ["Measurements", 9], [" ", 7], ["Summary", 5, 3, 4], ["Conclusion", 11]],
        ]
        expected = {
            ("summary", "page"): (4, 5),
            ("measurements", "page"): (8, 9),
            ("conclusion", "page"): (10, 11),
        }

    with SessionLocal.begin() as session:
        for index, (document_id, columns, data) in enumerate(
            zip((source, target), headers, rows, strict=True)
        ):
            session.add(
                DocumentTable(
                    document_id=document_id,
                    ordinal=0,
                    caption="Fixture table",
                    headers=columns,
                    structured_data=data,
                    markdown="",
                    page_start=index + 2,
                    page_end=index + 2,
                    docling_ref=f"fixture-table-{index}",
                )
            )

    response = client.post(
        "/api/comparisons", json={"document_a_id": str(source), "document_b_id": str(target)}
    )
    assert response.status_code == 202
    comparison_id = response.json()["id"]
    path = f"/api/comparisons/{comparison_id}"

    def process() -> list[str]:
        task_module.compare_temporal.run(comparison_id)
        assert client.get(path).json()["status"] == "READY"
        items = client.get(f"{path}/items").json()["items"]
        keys = [item["item_key"] for item in items]
        assert len(keys) == len(set(keys))
        numeric = [item for item in items if item["item_type"] == "NUMERIC"]
        assert len(numeric) == len(expected)
        for item in numeric:
            result = item["result"]
            row, column = result["row_key"], result["column"]
            old, new = expected[(row, column)]
            assert (result["source_raw"], result["target_raw"]) == (old, new)
            evidence = {e["side"]: e for e in item["evidence"]}
            for index, side in enumerate(("SOURCE", "TARGET")):
                entry = evidence[side]
                locator = entry["locator"]
                cell = rows[index][locator["row_index"]][locator["column_index"]]
                assert cell == entry["snapshot"]["raw_value"] == (old, new)[index]
                assert entry["document_id"] == str((source, target)[index])
                assert entry["table_id"] == item[f"{side.lower()}_table_id"]
                assert entry["page_numbers"] == [index + 2]
                assert entry["doc_item_refs"] == [f"fixture-table-{index}"]
        if pattern == "blank_rows":
            table = next(item for item in items if item["item_type"] == "TABLE")
            assert table["result"]["unidentified_numeric_rows"] == {
                "source": [0, 2],
                "target": [0, 2],
            }
            assert table["result"]["ambiguous_numeric_columns"] == {
                "source": [2, 3],
                "target": [2, 3],
            }
        return sorted(keys)

    first_keys = process()
    with SessionLocal.begin() as session:
        comparison = session.get(Comparison, uuid.UUID(comparison_id))
        assert comparison is not None
        comparison.status = "PENDING"
        comparison.processing_phase = "TABLE_COMPARISON"
    assert process() == first_keys


def test_previous_identity_requires_rebuild_for_current_evolution(
    client: TestClient,
    temporal_documents: tuple[uuid.UUID, uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(comparison_routes, "enqueue_comparison", lambda *_: True)
    settings = get_settings().model_copy(update={"auto_interpret_comparisons": False})
    monkeypatch.setattr(task_module, "get_settings", lambda: settings)
    source, target = temporal_documents
    request = {"document_a_id": str(source), "document_b_id": str(target)}
    old = client.post("/api/comparisons", json=request).json()["id"]
    old_path = f"/api/comparisons/{old}"
    evolution = "/api/temporal/families/temporal_fixture"

    with SessionLocal.begin() as session:
        comparison = session.get(Comparison, uuid.UUID(old))
        assert comparison is not None
        comparison.comparison_config_fingerprint = "a" * 64
        comparison.status = "FAILED"

    assert client.post(f"{old_path}/process").status_code == 409
    task_module.compare_temporal.run(old)
    assert client.get(old_path).json()["status"] == "FAILED"
    with SessionLocal.begin() as session:
        comparison = session.get(Comparison, uuid.UUID(old))
        assert comparison is not None
        comparison.status = "READY"

    assert client.get(old_path).json()["status"] == "READY"
    assert client.get(evolution).json()["timeline"]["pairs"][0]["comparison_state"] == (
        "STALE_OR_INCOMPATIBLE"
    )
    fresh = client.post("/api/comparisons", json=request).json()["id"]
    assert fresh != old
    task_module.compare_temporal.run(fresh)
    pair = client.get(evolution).json()["timeline"]["pairs"][0]
    assert pair["comparison_state"] == "READY"
    assert pair["comparison_id"] == fresh
