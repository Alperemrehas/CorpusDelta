import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from corpusdelta.api.routes import interpretations as interpretation_routes
from corpusdelta.core.config import get_settings
from corpusdelta.db.session import SessionLocal
from corpusdelta.models.comparison import Comparison, ComparisonEvidence, ComparisonItem
from corpusdelta.models.document import Document, DocumentStatus
from corpusdelta.models.interpretation import ComparisonInterpretation, InterpretationPacket
from corpusdelta.repositories.interpretations import InterpretationRepository
from corpusdelta.services.interpretation_identity import (
    deterministic_interpretation_input_fingerprint,
    requested_interpretation_fingerprint,
)
from corpusdelta.worker.celery_app import celery_app

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def require_integration_environment() -> None:
    if os.getenv("RUN_INTEGRATION_TESTS") != "1":
        pytest.skip("Set RUN_INTEGRATION_TESTS=1 to run database integration tests")


@pytest.fixture
def ready_comparison() -> Iterator[uuid.UUID]:
    source_id = uuid.uuid4()
    target_id = uuid.uuid4()
    comparison_id = uuid.uuid4()
    with SessionLocal.begin() as session:
        source = Document(
            id=source_id,
            title="API Fixture 2025",
            family_key="interpretation_api_fixture",
            year=2025,
            status=DocumentStatus.READY.value,
            original_filename="api-2025.pdf",
            content_type="application/pdf",
            file_size_bytes=10,
            sha256=uuid.uuid4().hex + uuid.uuid4().hex,
            source_path=f"{source_id}/source.pdf",
            extracted_metadata={},
        )
        target = Document(
            id=target_id,
            title="API Fixture 2026",
            family_key="interpretation_api_fixture",
            year=2026,
            status=DocumentStatus.READY.value,
            original_filename="api-2026.pdf",
            content_type="application/pdf",
            file_size_bytes=10,
            sha256=uuid.uuid4().hex + uuid.uuid4().hex,
            source_path=f"{target_id}/source.pdf",
            extracted_metadata={},
        )
        session.add_all([source, target])
        session.flush()
        session.add(
            Comparison(
                id=comparison_id,
                source_document_id=source_id,
                target_document_id=target_id,
                status="READY",
                algorithm_version=1,
                comparison_config_fingerprint="a" * 64,
                source_snapshot_fingerprint="b" * 64,
                target_snapshot_fingerprint="c" * 64,
                summary={"modified_sections": 1},
                metrics={},
            )
        )

    yield comparison_id

    with SessionLocal.begin() as session:
        for document in session.scalars(
            select(Document).where(Document.id.in_((source_id, target_id)))
        ):
            session.delete(document)


@pytest.fixture
def current_interpretation(
    ready_comparison: uuid.UUID,
) -> Iterator[tuple[uuid.UUID, uuid.UUID, tuple[uuid.UUID, uuid.UUID]]]:
    item_id = uuid.uuid4()
    evidence_ids = (uuid.uuid4(), uuid.uuid4())
    interpretation_id = uuid.uuid4()
    settings = get_settings()
    with SessionLocal.begin() as session:
        comparison = session.get(Comparison, ready_comparison)
        assert comparison is not None
        item = ComparisonItem(
            id=item_id,
            comparison_id=ready_comparison,
            item_key="section:api-results",
            item_type="SECTION",
            alignment_method="STRUCTURAL_PATH",
            alignment_score=1.0,
            change_type="MODIFIED",
            result={"prose_changed": True},
            ordinal=1,
        )
        session.add(item)
        session.flush()
        source = ComparisonEvidence(
            id=evidence_ids[0],
            comparison_item_id=item_id,
            side="SOURCE",
            document_id=comparison.source_document_id,
            page_numbers=[10],
            doc_item_refs=["#/texts/1"],
            locator={"heading": "Results"},
            snapshot={"text_excerpt": "Reported readiness was lower in 2025."},
        )
        target = ComparisonEvidence(
            id=evidence_ids[1],
            comparison_item_id=item_id,
            side="TARGET",
            document_id=comparison.target_document_id,
            page_numbers=[12],
            doc_item_refs=["#/texts/2"],
            locator={"heading": "Results"},
            snapshot={"text_excerpt": "Reported readiness improved in 2026."},
        )
        session.add_all([source, target])
        session.flush()
        interpretation = ComparisonInterpretation(
            id=interpretation_id,
            comparison_id=ready_comparison,
            is_current=True,
            status="READY",
            deterministic_input_fingerprint=deterministic_interpretation_input_fingerprint(
                comparison
            ),
            interpretation_config_fingerprint="d" * 64,
            requested_model=settings.ollama_analysis_model,
            canonical_model="gpt-oss:20b",
            model_digest="e" * 64,
            prompt_contract_version=settings.analysis_prompt_version,
            output_schema_version=settings.analysis_schema_version,
            packet_format_version=settings.analysis_packet_format_version,
            selection_version=settings.analysis_selection_version,
            temperature=settings.analysis_temperature,
            thinking_level=settings.analysis_think_level,
            configuration={"request_fingerprint": requested_interpretation_fingerprint(settings)},
            synthesis={
                "schema_version": 1,
                "headline": "Reported readiness improved",
                "overall_assessment": "IMPROVEMENT",
                "major_themes": ["Readiness"],
                "claims": [],
                "contradictions": [],
                "uncertainties": [],
                "coverage": {
                    "packets_available": 2,
                    "packets_included": 2,
                    "packets_omitted": 0,
                    "included_packet_keys": ["section:api:core", "section:api:detail"],
                    "omitted_packet_keys": [],
                    "upstream_omitted_packet_count": 0,
                    "upstream_omitted_item_count": 0,
                },
                "limitations": [],
            },
            metrics={"packet_count": 2, "level1_call_count": 2},
            completed_at=datetime.now(UTC),
        )
        session.add(interpretation)
        session.flush()
        packet_result = {
            "schema_version": 1,
            "packet_key": "section:api:core",
            "headline": "Reported readiness improved",
            "assessment": "IMPROVEMENT",
            "materiality": "MEDIUM",
            "claims": [
                {
                    "statement": "The later report describes improved readiness.",
                    "comparison_item_ids": [str(item_id)],
                    "evidence_ids": [str(evidence_ids[0]), str(evidence_ids[1])],
                    "numeric_fact_ids": [],
                    "confidence": "HIGH",
                    "caveat": None,
                }
            ],
            "contradictions": [],
            "uncertainties": [],
            "limitations": [],
        }
        for sequence, packet_key in enumerate(("section:api:core", "section:api:detail"), start=1):
            result = dict(packet_result)
            result["packet_key"] = packet_key
            session.add(
                InterpretationPacket(
                    interpretation_id=interpretation_id,
                    packet_key=packet_key,
                    packet_type="SECTION",
                    status="READY",
                    primary_comparison_item_id=item_id,
                    included_comparison_item_ids=[str(item_id)],
                    allowed_evidence_ids=[str(item) for item in evidence_ids],
                    packet_input_fingerprint=str(sequence) * 64,
                    sequence=sequence,
                    priority=sequence,
                    result=result,
                    metrics={"call_count": 1},
                    completed_at=datetime.now(UTC),
                )
            )

    yield interpretation_id, item_id, evidence_ids


def test_status_without_interpretation_is_non_disruptive(
    client: TestClient, ready_comparison: uuid.UUID
) -> None:
    response = client.get(f"/api/comparisons/{ready_comparison}/interpretation/status")
    assert response.status_code == 200
    assert response.json()["comparison_status"] == "READY"
    assert response.json()["currentness"] is None
    assert response.json()["current"] is None
    assert response.json()["candidate"] is None


def test_trigger_creates_candidate_and_dispatches_analysis_queue(
    client: TestClient,
    ready_comparison: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, list[str], str]] = []

    def fake_send_task(name: str, args: list[str], queue: str) -> SimpleNamespace:
        calls.append((name, args, queue))
        return SimpleNamespace(id="api-analysis-task")

    monkeypatch.setattr(celery_app, "send_task", fake_send_task)
    response = client.post(f"/api/comparisons/{ready_comparison}/interpretation")

    assert response.status_code == 202
    assert response.json()["created"] is True
    assert response.json()["enqueued"] is True
    assert calls == [
        (
            "corpusdelta.interpret_comparison",
            [response.json()["interpretation_id"]],
            get_settings().celery_analysis_queue,
        )
    ]
    with SessionLocal() as session:
        candidate = InterpretationRepository(session).active_candidate_for_comparison(
            ready_comparison
        )
        assert candidate is not None
        assert candidate.celery_task_id == "api-analysis-task"


def test_trigger_publication_failure_returns_503_and_keeps_recoverable_candidate(
    client: TestClient,
    ready_comparison: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_send_task(*_: object, **__: object) -> object:
        raise OSError("broker unavailable")

    monkeypatch.setattr(celery_app, "send_task", fail_send_task)
    response = client.post(f"/api/comparisons/{ready_comparison}/interpretation")
    assert response.status_code == 503
    with SessionLocal() as session:
        candidate = InterpretationRepository(session).latest_candidate_for_comparison(
            ready_comparison
        )
        assert candidate is not None
        assert candidate.status == "FAILED"
        assert candidate.error_message == "Analysis task could not be enqueued"


def test_result_and_paginated_packets_expose_only_current_validated_evidence(
    client: TestClient,
    ready_comparison: uuid.UUID,
    current_interpretation: tuple[uuid.UUID, uuid.UUID, tuple[uuid.UUID, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    interpretation_id, item_id, evidence_ids = current_interpretation
    monkeypatch.setattr(interpretation_routes, "evaluate_currentness", lambda *_: "CURRENT")

    result = client.get(f"/api/comparisons/{ready_comparison}/interpretation")
    assert result.status_code == 200
    assert result.json()["interpretation_id"] == str(interpretation_id)
    assert result.json()["currentness"] == "CURRENT"
    assert result.json()["synthesis"]["overall_assessment"] == "IMPROVEMENT"
    assert result.json()["packet_count"] == 2
    assert "configuration" not in result.json()

    packets = client.get(
        f"/api/comparisons/{ready_comparison}/interpretation/packets?offset=1&limit=1"
    )
    assert packets.status_code == 200
    body = packets.json()
    assert body["total"] == 2
    assert len(body["items"]) == 1
    assert body["items"][0]["sequence"] == 2
    assert body["items"][0]["included_comparison_item_ids"] == [str(item_id)]
    returned_evidence = body["items"][0]["evidence"]
    assert [item["id"] for item in returned_evidence] == [str(item) for item in evidence_ids]
    assert returned_evidence[0]["snapshot"]["text_excerpt"].startswith("Reported readiness")


def test_status_keeps_stale_current_visible_when_replacement_failed(
    client: TestClient,
    ready_comparison: uuid.UUID,
    current_interpretation: tuple[uuid.UUID, uuid.UUID, tuple[uuid.UUID, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current_id, _, _ = current_interpretation
    settings = get_settings()
    with SessionLocal.begin() as session:
        session.add(
            ComparisonInterpretation(
                comparison_id=ready_comparison,
                is_current=False,
                supersedes_interpretation_id=current_id,
                status="FAILED",
                deterministic_input_fingerprint="a" * 64,
                interpretation_config_fingerprint="b" * 64,
                requested_model=settings.ollama_analysis_model,
                prompt_contract_version=settings.analysis_prompt_version,
                output_schema_version=settings.analysis_schema_version,
                packet_format_version=settings.analysis_packet_format_version,
                selection_version=settings.analysis_selection_version,
                temperature=settings.analysis_temperature,
                thinking_level=settings.analysis_think_level,
                configuration={},
                synthesis={},
                metrics={},
                error_message="AI interpretation failed",
                completed_at=datetime.now(UTC),
            )
        )
    monkeypatch.setattr(interpretation_routes, "evaluate_currentness", lambda *_: "STALE")

    response = client.get(f"/api/comparisons/{ready_comparison}/interpretation/status")
    assert response.status_code == 200
    body = response.json()
    assert body["currentness"] == "STALE"
    assert body["current"]["id"] == str(current_id)
    assert body["current"]["status"] == "READY"
    assert body["candidate"]["status"] == "FAILED"
    assert body["candidate"]["error_message"] == "AI interpretation failed"


def test_process_retries_matching_failed_candidate(
    client: TestClient,
    ready_comparison: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    with SessionLocal.begin() as session:
        comparison = session.get(Comparison, ready_comparison)
        assert comparison is not None
        failed = ComparisonInterpretation(
            comparison_id=ready_comparison,
            is_current=False,
            status="FAILED",
            deterministic_input_fingerprint=deterministic_interpretation_input_fingerprint(
                comparison
            ),
            interpretation_config_fingerprint=requested_interpretation_fingerprint(settings),
            requested_model=settings.ollama_analysis_model,
            prompt_contract_version=settings.analysis_prompt_version,
            output_schema_version=settings.analysis_schema_version,
            packet_format_version=settings.analysis_packet_format_version,
            selection_version=settings.analysis_selection_version,
            temperature=settings.analysis_temperature,
            thinking_level=settings.analysis_think_level,
            configuration={"request_fingerprint": requested_interpretation_fingerprint(settings)},
            synthesis={},
            metrics={},
            error_message="Analysis task could not be enqueued",
            completed_at=datetime.now(UTC),
        )
        session.add(failed)
        session.flush()
        failed_id = failed.id

    monkeypatch.setattr(
        celery_app,
        "send_task",
        lambda *_args, **_kwargs: SimpleNamespace(id="retried-api-task"),
    )
    response = client.post(f"/api/comparisons/{ready_comparison}/interpretation/process")
    assert response.status_code == 202
    assert response.json()["interpretation_id"] == str(failed_id)
    assert response.json()["created"] is False
    assert response.json()["enqueued"] is True

    with SessionLocal() as session:
        retried = session.get(ComparisonInterpretation, failed_id)
        assert retried is not None
        assert retried.status == "PENDING"
        assert retried.celery_task_id == "retried-api-task"
        assert retried.error_message is None
        assert retried.completed_at is None


def test_result_without_successful_current_returns_404(
    client: TestClient, ready_comparison: uuid.UUID
) -> None:
    response = client.get(f"/api/comparisons/{ready_comparison}/interpretation")
    assert response.status_code == 404


def test_force_trigger_stages_replacement_without_hiding_current_result(
    client: TestClient,
    ready_comparison: uuid.UUID,
    current_interpretation: tuple[uuid.UUID, uuid.UUID, tuple[uuid.UUID, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current_id, _, _ = current_interpretation
    monkeypatch.setattr(interpretation_routes, "evaluate_currentness", lambda *_: "CURRENT")
    monkeypatch.setattr(
        celery_app,
        "send_task",
        lambda *_args, **_kwargs: SimpleNamespace(id="forced-replacement-task"),
    )

    response = client.post(f"/api/comparisons/{ready_comparison}/interpretation?force=true")
    assert response.status_code == 202
    assert response.json()["created"] is True
    assert response.json()["reused_current"] is False

    with SessionLocal() as session:
        repository = InterpretationRepository(session)
        current = repository.current_for_comparison(ready_comparison)
        candidate = repository.active_candidate_for_comparison(ready_comparison)
        assert current is not None
        assert current.id == current_id
        assert current.status == "READY"
        assert candidate is not None
        assert candidate.supersedes_interpretation_id == current_id
        assert candidate.celery_task_id == "forced-replacement-task"


def test_trigger_reuses_current_ready_result_with_200(
    client: TestClient,
    ready_comparison: uuid.UUID,
    current_interpretation: tuple[uuid.UUID, uuid.UUID, tuple[uuid.UUID, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current_id, _, _ = current_interpretation
    monkeypatch.setattr(interpretation_routes, "evaluate_currentness", lambda *_: "CURRENT")

    def unexpected_send(*_: object, **__: object) -> object:
        raise AssertionError("current interpretation should not be republished")

    monkeypatch.setattr(celery_app, "send_task", unexpected_send)
    response = client.post(f"/api/comparisons/{ready_comparison}/interpretation")
    assert response.status_code == 200
    assert response.json()["interpretation_id"] == str(current_id)
    assert response.json()["reused_current"] is True
    assert response.json()["enqueued"] is False
