import json
import os
import uuid
from collections.abc import Iterator
from unittest.mock import Mock

import httpx
import pytest
from sqlalchemy import func, select

from corpusdelta.core.config import get_settings
from corpusdelta.db.session import SessionLocal, engine
from corpusdelta.models.comparison import (
    ChangeType,
    Comparison,
    ComparisonEvidence,
    ComparisonItem,
    ComparisonItemType,
    ComparisonStatus,
)
from corpusdelta.models.document import Document, DocumentStatus
from corpusdelta.models.interpretation import ComparisonInterpretation, InterpretationStatus
from corpusdelta.repositories.interpretations import InterpretationRepository
from corpusdelta.services.analysis_jobs import (
    ensure_interpretation_candidate,
    request_interpretation,
)
from corpusdelta.services.analysis_lifecycle import InterpretationAnalysisService
from corpusdelta.services.analysis_llm import OllamaAnalysisClient
from corpusdelta.worker.tasks.interpret_comparison import mark_interpretation_failed

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def require_integration_environment() -> None:
    if os.getenv("RUN_INTEGRATION_TESTS") != "1":
        pytest.skip("Set RUN_INTEGRATION_TESTS=1 to run database integration tests")


@pytest.fixture
def ready_comparison() -> Iterator[tuple[uuid.UUID, uuid.UUID, tuple[uuid.UUID, uuid.UUID]]]:
    source_id = uuid.uuid4()
    target_id = uuid.uuid4()
    comparison_id = uuid.uuid4()
    item_id = uuid.uuid4()
    evidence_ids = (uuid.uuid4(), uuid.uuid4())
    with SessionLocal.begin() as session:
        source = Document(
            id=source_id,
            title="Fixture 2025",
            family_key="interpretation_fixture",
            year=2025,
            status=DocumentStatus.READY.value,
            original_filename="fixture-2025.pdf",
            content_type="application/pdf",
            file_size_bytes=10,
            sha256=uuid.uuid4().hex + uuid.uuid4().hex,
            source_path=f"{source_id}/source.pdf",
            extracted_metadata={},
        )
        target = Document(
            id=target_id,
            title="Fixture 2026",
            family_key="interpretation_fixture",
            year=2026,
            status=DocumentStatus.READY.value,
            original_filename="fixture-2026.pdf",
            content_type="application/pdf",
            file_size_bytes=10,
            sha256=uuid.uuid4().hex + uuid.uuid4().hex,
            source_path=f"{target_id}/source.pdf",
            extracted_metadata={},
        )
        comparison = Comparison(
            id=comparison_id,
            source_document_id=source_id,
            target_document_id=target_id,
            status=ComparisonStatus.READY.value,
            algorithm_version=1,
            comparison_config_fingerprint="a" * 64,
            source_snapshot_fingerprint="b" * 64,
            target_snapshot_fingerprint="c" * 64,
            summary={"modified_sections": 1},
            metrics={},
        )
        item = ComparisonItem(
            id=item_id,
            comparison_id=comparison_id,
            item_key="section:fixture-results",
            item_type=ComparisonItemType.SECTION.value,
            alignment_method="STRUCTURAL_PATH",
            alignment_score=1.0,
            change_type=ChangeType.MODIFIED.value,
            result={
                "schema_version": 1,
                "prose_changed": True,
                "structural_changes": {
                    "heading_changed": False,
                    "level_changed": False,
                    "position_changed": False,
                },
            },
            ordinal=0,
        )
        item.evidence.extend(
            [
                ComparisonEvidence(
                    id=evidence_ids[0],
                    comparison_item_id=item_id,
                    side="SOURCE",
                    document_id=source_id,
                    page_numbers=[10],
                    doc_item_refs=["#/texts/1"],
                    locator={},
                    snapshot={"text_excerpt": "The earlier report wording."},
                ),
                ComparisonEvidence(
                    id=evidence_ids[1],
                    comparison_item_id=item_id,
                    side="TARGET",
                    document_id=target_id,
                    page_numbers=[12],
                    doc_item_refs=["#/texts/1"],
                    locator={},
                    snapshot={"text_excerpt": "The later report wording changed."},
                ),
            ]
        )
        # Comparison references documents by foreign key, but the model does not
        # expose source/target ORM relationships that would give SQLAlchemy an
        # insertion dependency. Persist the fixture documents first so their
        # foreign-key targets exist before the comparison is flushed.
        session.add_all([source, target])
        session.flush()
        session.add_all([comparison, item])

    yield comparison_id, item_id, evidence_ids

    with SessionLocal.begin() as session:
        for document in session.scalars(
            select(Document).where(Document.id.in_((source_id, target_id)))
        ):
            session.delete(document)


def analysis_transport(
    item_id: uuid.UUID,
    evidence_ids: tuple[uuid.UUID, uuid.UUID],
) -> httpx.MockTransport:
    packet_key = f"section:{item_id}:core"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={"models": [{"name": "gpt-oss:20b", "digest": "d" * 64}]},
            )
        payload = json.loads(request.content)
        schema_properties = payload["format"]["properties"]
        claim = {
            "statement": "The supplied section changed between the two reports.",
            "comparison_item_ids": [str(item_id)],
            "evidence_ids": [str(evidence_ids[0]), str(evidence_ids[1])],
            "numeric_fact_ids": [],
            "confidence": "HIGH",
            "caveat": None,
        }
        if "packet_key" in schema_properties:
            output = {
                "schema_version": 2,
                "packet_key": packet_key,
                "headline": "Section wording changed",
                "assessment": "MIXED",
                "materiality": "MEDIUM",
                "claims": [claim],
                "contradictions": [],
                "uncertainties": [],
                "limitations": [],
            }
        else:
            observation_id = payload["format"]["$defs"]["Level2GroundedTheme"]["properties"][
                "observation_ids"
            ]["items"]["enum"][0]
            # Schema-v2 Level 2 is grouping only: coverage, claims, contradictions, and the
            # schema version are deterministic envelope fields the model never emits.
            assert set(payload["format"]["properties"]) == {"major_themes"}
            output = {
                "major_themes": [
                    {
                        "title": "Documented section change",
                        "observation_ids": [observation_id],
                    }
                ],
            }
        return httpx.Response(
            200,
            json={
                "model": "gpt-oss:20b",
                "done": True,
                "done_reason": "stop",
                "message": {"content": json.dumps(output)},
                "prompt_eval_count": 20,
                "eval_count": 10,
            },
        )

    return httpx.MockTransport(handler)


def process_candidate(
    interpretation_id: uuid.UUID,
    item_id: uuid.UUID,
    evidence_ids: tuple[uuid.UUID, uuid.UUID],
) -> None:
    settings = get_settings()
    transport = analysis_transport(item_id, evidence_ids)
    service = InterpretationAnalysisService(
        engine,
        SessionLocal,
        settings,
        client_factory=lambda configured: OllamaAnalysisClient(configured, transport),
    )
    service.process(interpretation_id)


def test_candidate_is_promoted_and_superseded_current_is_deleted(
    ready_comparison: tuple[uuid.UUID, uuid.UUID, tuple[uuid.UUID, uuid.UUID]],
) -> None:
    comparison_id, item_id, evidence_ids = ready_comparison
    settings = get_settings()
    with SessionLocal.begin() as session:
        first, created, reused = ensure_interpretation_candidate(session, comparison_id, settings)
        first_id = first.id
        assert created is True
        assert reused is False

    process_candidate(first_id, item_id, evidence_ids)

    with SessionLocal.begin() as session:
        repository = InterpretationRepository(session)
        current = repository.current_for_comparison(comparison_id)
        assert current is not None
        assert current.id == first_id
        assert current.status == InterpretationStatus.READY.value
        # Schema-v2 envelope: grounded themes from the model, everything else deterministic.
        assert current.synthesis["schema_version"] == 2
        assert current.synthesis["overall_assessment"] is None
        assert current.synthesis["headline"] is None
        assert current.synthesis["claims"] == []
        assert current.synthesis["contradictions"] == []
        assert current.synthesis["coverage"]["synthesis_scope"] == "COMPLETE"
        assert current.synthesis["coverage"]["observations_offered"] == 1
        theme = current.synthesis["major_themes"][0]
        assert theme["title"] == "Documented section change"
        assert len(theme["observation_ids"]) == 1
        assert theme["observation_ids"][0].startswith("l1obs:")
        assert all(
            packet.status == InterpretationStatus.READY.value
            for packet in repository.packets(first_id)
        )
        same, created, reused = ensure_interpretation_candidate(session, comparison_id, settings)
        assert same.id == first_id
        assert created is False
        assert reused is True

        replacement, created, reused = ensure_interpretation_candidate(
            session, comparison_id, settings, force=True
        )
        replacement_id = replacement.id
        assert created is True
        assert reused is False
        assert replacement.supersedes_interpretation_id == first_id
        preserved = repository.current_for_comparison(comparison_id)
        assert preserved is not None
        assert preserved.id == first_id

    process_candidate(replacement_id, item_id, evidence_ids)

    with SessionLocal() as session:
        rows = list(
            session.scalars(
                select(ComparisonInterpretation).where(
                    ComparisonInterpretation.comparison_id == comparison_id
                )
            )
        )
        assert [row.id for row in rows] == [replacement_id]
        assert rows[0].is_current is True
        assert rows[0].status == InterpretationStatus.READY.value


def test_failed_replacement_preserves_previous_current(
    ready_comparison: tuple[uuid.UUID, uuid.UUID, tuple[uuid.UUID, uuid.UUID]],
) -> None:
    comparison_id, item_id, evidence_ids = ready_comparison
    settings = get_settings()
    with SessionLocal.begin() as session:
        current, _, _ = ensure_interpretation_candidate(session, comparison_id, settings)
        current_id = current.id
    process_candidate(current_id, item_id, evidence_ids)

    with SessionLocal.begin() as session:
        replacement, _, _ = ensure_interpretation_candidate(
            session, comparison_id, settings, force=True
        )
        replacement_id = replacement.id

    mark_interpretation_failed(replacement_id, "validation failed")

    with SessionLocal() as session:
        repository = InterpretationRepository(session)
        current = repository.current_for_comparison(comparison_id)
        failed = repository.get(replacement_id)
        assert current is not None
        assert current.id == current_id
        assert current.status == InterpretationStatus.READY.value
        assert failed is not None
        assert failed.status == InterpretationStatus.FAILED.value
        assert failed.is_current is False


def test_request_dispatches_only_to_dedicated_analysis_queue(
    ready_comparison: tuple[uuid.UUID, uuid.UUID, tuple[uuid.UUID, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    comparison_id, _, _ = ready_comparison
    send_task = Mock(return_value=Mock(id="analysis-task-1"))
    from corpusdelta.worker import celery_app as celery_module

    monkeypatch.setattr(celery_module.celery_app, "send_task", send_task)

    result = request_interpretation(comparison_id, SessionLocal, get_settings())
    duplicate = request_interpretation(comparison_id, SessionLocal, get_settings())

    assert result.enqueued is True
    assert duplicate.interpretation_id == result.interpretation_id
    assert duplicate.enqueued is False
    send_task.assert_called_once()
    assert send_task.call_args.kwargs["queue"] == get_settings().celery_analysis_queue
    with SessionLocal() as session:
        interpretation = InterpretationRepository(session).get(result.interpretation_id)
        assert interpretation is not None
        assert interpretation.celery_task_id == "analysis-task-1"
        assert interpretation.status == InterpretationStatus.PENDING.value


def test_only_one_current_generation_exists_after_promotion(
    ready_comparison: tuple[uuid.UUID, uuid.UUID, tuple[uuid.UUID, uuid.UUID]],
) -> None:
    comparison_id, item_id, evidence_ids = ready_comparison
    with SessionLocal.begin() as session:
        candidate, _, _ = ensure_interpretation_candidate(session, comparison_id, get_settings())
        candidate_id = candidate.id
    process_candidate(candidate_id, item_id, evidence_ids)

    with SessionLocal() as session:
        current_count = session.scalar(
            select(func.count())
            .select_from(ComparisonInterpretation)
            .where(
                ComparisonInterpretation.comparison_id == comparison_id,
                ComparisonInterpretation.is_current.is_(True),
            )
        )
        assert current_count == 1
