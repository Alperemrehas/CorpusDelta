import os
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from corpusdelta.core.config import get_settings
from corpusdelta.db.session import SessionLocal
from corpusdelta.models.comparison import Comparison, ComparisonEvidence, ComparisonItem
from corpusdelta.models.document import Document, DocumentSection, DocumentTable
from corpusdelta.services.comparison_identity import (
    comparison_config_fingerprint,
    document_snapshot_fingerprint,
)

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def require_integration_environment() -> None:
    if os.getenv("RUN_INTEGRATION_TESTS") != "1":
        pytest.skip("Set RUN_INTEGRATION_TESTS=1 to run database integration tests")


def _document(family: str, year: int) -> Document:
    identifier = uuid.uuid4()
    return Document(
        id=identifier,
        title=f"Generic edition {year}",
        family_key=family,
        year=year,
        status="READY",
        original_filename=f"edition-{year}.pdf",
        content_type="application/pdf",
        file_size_bytes=10,
        sha256=uuid.uuid4().hex + uuid.uuid4().hex,
        source_path=f"{identifier}/source.pdf",
        extracted_metadata={},
    )


def _item_evidence(
    item: ComparisonItem,
    side: str,
    document_id: uuid.UUID,
    *,
    section_id: uuid.UUID | None = None,
    table_id: uuid.UUID | None = None,
) -> ComparisonEvidence:
    return ComparisonEvidence(
        comparison_item_id=item.id,
        side=side,
        document_id=document_id,
        section_id=section_id,
        table_id=table_id,
        page_numbers=[1],
        doc_item_refs=[f"#/texts/{side.lower()}"],
        locator={},
        snapshot={"excerpt": "deterministic fixture evidence"},
    )


def _comparison(
    source: Document,
    target: Document,
    source_section: DocumentSection,
    target_section: DocumentSection,
    source_table: DocumentTable,
    target_table: DocumentTable,
) -> Comparison:
    settings = get_settings()
    with SessionLocal() as session:
        source_snapshot, _ = document_snapshot_fingerprint(session, source, settings)
        target_snapshot, _ = document_snapshot_fingerprint(session, target, settings)
    comparison = Comparison(
        source_document_id=source.id,
        target_document_id=target.id,
        status="READY",
        algorithm_version=settings.comparison_algorithm_version,
        comparison_config_fingerprint=comparison_config_fingerprint(settings),
        source_snapshot_fingerprint=source_snapshot,
        target_snapshot_fingerprint=target_snapshot,
        summary={},
        metrics={},
    )
    section_item = ComparisonItem(
        comparison_id=comparison.id,
        item_key=f"section:{source_section.id}:{target_section.id}",
        item_type="SECTION",
        source_section_id=source_section.id,
        target_section_id=target_section.id,
        alignment_method="EXACT_PATH",
        alignment_score=1.0,
        change_type="MODIFIED",
        result={"schema_version": 1, "prose_changed": True},
        ordinal=0,
    )
    section_item.evidence = [
        _item_evidence(section_item, "SOURCE", source.id, section_id=source_section.id),
        _item_evidence(section_item, "TARGET", target.id, section_id=target_section.id),
    ]
    table_item = ComparisonItem(
        comparison_id=comparison.id,
        parent_item_id=section_item.id,
        item_key=f"table:{source_table.id}:{target_table.id}",
        item_type="TABLE",
        source_section_id=source_section.id,
        target_section_id=target_section.id,
        source_table_id=source_table.id,
        target_table_id=target_table.id,
        alignment_method="EXACT_HEADERS",
        alignment_score=1.0,
        change_type="MODIFIED",
        result={"schema_version": 1, "numeric_changes": 1},
        ordinal=1,
    )
    table_item.evidence = [
        _item_evidence(
            table_item,
            "SOURCE",
            source.id,
            section_id=source_section.id,
            table_id=source_table.id,
        ),
        _item_evidence(
            table_item,
            "TARGET",
            target.id,
            section_id=target_section.id,
            table_id=target_table.id,
        ),
    ]
    source_value = str(source.year - 2020)
    target_value = str(target.year - 2020)
    numeric_item = ComparisonItem(
        comparison_id=comparison.id,
        parent_item_id=table_item.id,
        item_key=f"numeric:{source_table.id}:{target_table.id}:metric:total",
        item_type="NUMERIC",
        source_section_id=source_section.id,
        target_section_id=target_section.id,
        source_table_id=source_table.id,
        target_table_id=target_table.id,
        alignment_method="ROW_COLUMN_KEY",
        alignment_score=1.0,
        change_type="MODIFIED",
        result={
            "schema_version": 1,
            "row_key": "metric",
            "column": "total",
            "source_raw": source_value,
            "target_raw": target_value,
            "source_value": source_value,
            "target_value": target_value,
            "absolute_delta": "1",
            "relative_percentage_change": None,
            "percentage_point_delta": None,
            "comparable": True,
        },
        ordinal=2,
    )
    numeric_item.evidence = [
        _item_evidence(
            numeric_item,
            "SOURCE",
            source.id,
            section_id=source_section.id,
            table_id=source_table.id,
        ),
        _item_evidence(
            numeric_item,
            "TARGET",
            target.id,
            section_id=target_section.id,
            table_id=target_table.id,
        ),
    ]
    comparison.items = [section_item, table_item, numeric_item]
    return comparison


@pytest.fixture
def three_editions() -> Iterator[tuple[str, list[Document], list[Comparison]]]:
    family = f"temporal_acceptance_{uuid.uuid4().hex}"
    documents = [_document(family, year) for year in (2024, 2025, 2026)]
    sections = [
        DocumentSection(
            document_id=document.id,
            ordinal=0,
            title="Results",
            level=1,
            text=f"Results for {document.year}",
            provenance=[],
        )
        for document in documents
    ]
    tables = [
        DocumentTable(
            document_id=document.id,
            section_id=section.id,
            ordinal=0,
            caption="Totals",
            headers=["metric", "total"],
            structured_data=[["metric", str(document.year - 2020)]],
            markdown="| metric | total |",
            provenance=[],
        )
        for document, section in zip(documents, sections, strict=True)
    ]
    with SessionLocal.begin() as session:
        session.add_all(documents)
        session.add_all(sections)
        session.add_all(tables)
    comparisons = [
        _comparison(
            documents[index],
            documents[index + 1],
            sections[index],
            sections[index + 1],
            tables[index],
            tables[index + 1],
        )
        for index in range(2)
    ]
    try:
        yield family, documents, comparisons
    finally:
        with SessionLocal.begin() as session:
            for document in session.scalars(
                select(Document).where(Document.id.in_([value.id for value in documents]))
            ):
                session.delete(document)


def _counts() -> tuple[int, int, int]:
    with SessionLocal() as session:
        return (
            session.scalar(select(func.count()).select_from(Comparison)) or 0,
            session.scalar(select(func.count()).select_from(ComparisonItem)) or 0,
            session.scalar(select(func.count()).select_from(ComparisonEvidence)) or 0,
        )


def test_three_edition_api_acceptance(
    client: TestClient,
    three_editions: tuple[str, list[Document], list[Comparison]],
) -> None:
    family, _documents, comparisons = three_editions
    with SessionLocal.begin() as session:
        session.add_all(comparisons)
    before = _counts()

    first = client.get(f"/api/temporal/families/{family}")
    second = client.get(f"/api/temporal/families/{family}")

    assert first.status_code == 200
    assert first.json() == second.json()
    payload = first.json()
    assert [item["year"] for item in payload["timeline"]["editions"]] == [2024, 2025, 2026]
    assert len(payload["timeline"]["pairs"]) == 2
    assert all(item["comparison_state"] == "READY" for item in payload["timeline"]["pairs"])
    assert [item["comparison_id"] for item in payload["timeline"]["pairs"]] == [
        str(value.id) for value in comparisons
    ]
    assert len(payload["lineage"]["structural_lineages"][0]["points"]) == 3
    numeric = payload["lineage"]["numeric_series"][0]
    assert len(numeric["points"]) == 3
    assert numeric["trend"] == "INCREASING"
    assert numeric["authority"][0]["evidence_ids"]
    assert len(payload["timeline"]["temporal_plan_fingerprint"]) == 64
    assert len(payload["lineage"]["temporal_lineage_fingerprint"]) == 64
    assert _counts() == before


def test_missing_boundary_returns_later_independent_lineage(
    client: TestClient,
    three_editions: tuple[str, list[Document], list[Comparison]],
) -> None:
    family, _documents, comparisons = three_editions
    with SessionLocal.begin() as session:
        session.add(comparisons[1])

    response = client.get(f"/api/temporal/families/{family}")

    assert response.status_code == 200
    payload = response.json()
    assert [pair["comparison_state"] for pair in payload["timeline"]["pairs"]] == [
        "MISSING",
        "READY",
    ]
    assert any(
        item["break_type"] == "PLAN_BOUNDARY" and item["reason"] == "MISSING"
        for item in payload["lineage"]["breaks"]
    )
    assert all(
        point["year"] >= 2025
        for lineage in payload["lineage"]["structural_lineages"]
        for point in lineage["points"]
    )


def test_empty_and_invalid_family_contract(client: TestClient) -> None:
    empty = client.get("/api/temporal/families/unknown_family")
    invalid = client.get("/api/temporal/families/Invalid-Family")

    assert empty.status_code == 200
    assert empty.json()["timeline"]["editions"] == []
    assert invalid.status_code == 400
