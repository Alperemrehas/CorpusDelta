import uuid
from typing import Self

import pytest

from corpusdelta.core.config import get_settings
from corpusdelta.models.comparison import Comparison
from corpusdelta.models.interpretation import ComparisonInterpretation, InterpretationPacket
from corpusdelta.schemas.interpretation import (
    InterpretationClaim,
    Level1PacketInterpretation,
    Level2ComparisonSynthesis,
    Level2GroundedTheme,
    Level2PacketSummary,
    Level2SynthesisCoverage,
)
from corpusdelta.services.analysis_llm import TransientAnalysisLLMError
from corpusdelta.services.interpretation_api import (
    InterpretationPresentationError,
    evaluate_currentness,
    grounded_observation_responses,
)
from corpusdelta.services.interpretation_identity import (
    deterministic_interpretation_input_fingerprint,
    requested_interpretation_fingerprint,
)
from corpusdelta.services.level2_observations import build_level2_observation_projection
from corpusdelta.services.ollama_models import ResolvedModel


def comparison() -> Comparison:
    return Comparison(
        id=uuid.uuid4(),
        source_document_id=uuid.uuid4(),
        target_document_id=uuid.uuid4(),
        status="READY",
        algorithm_version=1,
        comparison_config_fingerprint="a" * 64,
        source_snapshot_fingerprint="b" * 64,
        target_snapshot_fingerprint="c" * 64,
        summary={},
        metrics={},
    )


def current_for(item: Comparison) -> ComparisonInterpretation:
    settings = get_settings()
    return ComparisonInterpretation(
        id=uuid.uuid4(),
        comparison_id=item.id,
        is_current=True,
        status="READY",
        deterministic_input_fingerprint=deterministic_interpretation_input_fingerprint(item),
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
        synthesis={},
        metrics={},
    )


class MatchingClient:
    def __init__(self, _settings: object) -> None:
        pass

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def resolve_model(self) -> ResolvedModel:
        return ResolvedModel(
            requested="gpt-oss:20b",
            canonical_name="gpt-oss:20b",
            digest="e" * 64,
        )


class ChangedModelClient(MatchingClient):
    def resolve_model(self) -> ResolvedModel:
        return ResolvedModel(
            requested="gpt-oss:20b",
            canonical_name="gpt-oss:20b",
            digest="f" * 64,
        )


class OfflineClient(MatchingClient):
    def resolve_model(self) -> ResolvedModel:
        raise TransientAnalysisLLMError("offline")


def test_no_current_interpretation_has_no_currentness() -> None:
    assert evaluate_currentness(comparison(), None, None, get_settings()) is None


def test_replacement_candidate_marks_current_result_stale_without_model_probe() -> None:
    item = comparison()
    current = current_for(item)
    candidate = ComparisonInterpretation(
        id=uuid.uuid4(),
        comparison_id=item.id,
        is_current=False,
        supersedes_interpretation_id=current.id,
        status="PROCESSING",
        requested_model="gpt-oss:20b",
        prompt_contract_version=1,
        output_schema_version=1,
        packet_format_version=1,
        selection_version=1,
        temperature=0,
        thinking_level="medium",
        configuration={},
        synthesis={},
        metrics={},
    )
    assert evaluate_currentness(item, current, candidate, get_settings()) == "STALE"


def test_requested_configuration_change_marks_current_result_stale() -> None:
    item = comparison()
    current = current_for(item)
    current.configuration = {"request_fingerprint": "0" * 64}
    assert evaluate_currentness(item, current, None, get_settings()) == "STALE"


def test_matching_resolved_model_is_current() -> None:
    item = comparison()
    current = current_for(item)
    assert (
        evaluate_currentness(
            item,
            current,
            None,
            get_settings(),
            client_factory=MatchingClient,  # type: ignore[arg-type]
        )
        == "CURRENT"
    )


def test_changed_model_digest_marks_current_result_stale() -> None:
    item = comparison()
    current = current_for(item)
    assert (
        evaluate_currentness(
            item,
            current,
            None,
            get_settings(),
            client_factory=ChangedModelClient,  # type: ignore[arg-type]
        )
        == "STALE"
    )


def test_ollama_unavailable_returns_unknown_without_changing_result() -> None:
    item = comparison()
    current = current_for(item)
    assert (
        evaluate_currentness(
            item,
            current,
            None,
            get_settings(),
            client_factory=OfflineClient,  # type: ignore[arg-type]
        )
        == "UNKNOWN"
    )


def test_schema_v2_result_resolves_grounded_observation_from_level1_packet() -> None:
    claim = InterpretationClaim(
        statement="Metric A increased for Entity A.",
        comparison_item_ids=[uuid.uuid4()],
        evidence_ids=[uuid.uuid4()],
        numeric_fact_ids=["numeric:entity-a:metric-a"],
        confidence="HIGH",
        caveat="Only authoritative rows were compared.",
    )
    result = Level1PacketInterpretation(
        schema_version=2,
        packet_key="packet:entity-a",
        headline="Entity A changed",
        assessment="IMPROVEMENT",
        materiality="MEDIUM",
        claims=[claim],
        contradictions=[],
        uncertainties=[],
        limitations=[],
    )
    summary = Level2PacketSummary(
        packet_key=result.packet_key,
        sequence=1,
        priority=1,
        headline=result.headline,
        assessment=result.assessment,
        materiality=result.materiality,
        claims=result.claims,
        contradictions=result.contradictions,
        uncertainties=result.uncertainties,
        limitations=result.limitations,
    )
    observation_id = build_level2_observation_projection([summary]).catalog[0].observation_id
    coverage = Level2SynthesisCoverage(
        packets_available=1,
        packets_included=1,
        packets_omitted=0,
        included_packet_keys=[result.packet_key],
        omitted_packet_keys=[],
        upstream_omitted_packet_count=0,
        upstream_omitted_item_count=0,
        observations_available=1,
        observations_offered=1,
        observations_omitted=0,
        synthesis_scope="COMPLETE",
    )
    synthesis = Level2ComparisonSynthesis(
        schema_version=2,
        headline=None,
        overall_assessment=None,
        major_themes=[
            Level2GroundedTheme(
                title="Reported change",
                observation_ids=[observation_id],
            )
        ],
        claims=[],
        contradictions=[],
        uncertainties=[],
        coverage=coverage,
        limitations=[],
    )
    interpretation = current_for(comparison())
    interpretation.output_schema_version = 2
    packet_row = InterpretationPacket(
        id=uuid.uuid4(),
        interpretation_id=interpretation.id,
        packet_key=result.packet_key,
        packet_type="SECTION",
        status="READY",
        primary_comparison_item_id=None,
        included_comparison_item_ids=[],
        allowed_evidence_ids=[],
        packet_input_fingerprint="a" * 64,
        sequence=1,
        priority=1,
        result=result.model_dump(mode="json"),
        metrics={},
    )

    resolved = grounded_observation_responses(interpretation, synthesis, [packet_row])

    assert len(resolved) == 1
    assert resolved[0].observation_id == observation_id
    assert resolved[0].statement == claim.statement
    assert resolved[0].caveat == claim.caveat
    assert resolved[0].evidence_reference_count == 1
    assert resolved[0].numeric_reference_count == 1


def test_schema_v1_result_has_no_grounded_observation_projection() -> None:
    interpretation = current_for(comparison())
    interpretation.output_schema_version = 1
    synthesis = Level2ComparisonSynthesis(
        schema_version=1,
        headline="Historical synthesis",
        overall_assessment="NEUTRAL",
        major_themes=["Historical theme"],
        claims=[],
        contradictions=[],
        uncertainties=[],
        coverage=Level2SynthesisCoverage(
            packets_available=1,
            packets_included=1,
            packets_omitted=0,
            included_packet_keys=["packet:historical"],
            omitted_packet_keys=[],
            upstream_omitted_packet_count=0,
            upstream_omitted_item_count=0,
        ),
        limitations=[],
    )

    assert grounded_observation_responses(interpretation, synthesis, []) == []


def test_schema_v2_result_rejects_reference_to_missing_level1_authority() -> None:
    interpretation = current_for(comparison())
    interpretation.output_schema_version = 2
    synthesis = Level2ComparisonSynthesis(
        schema_version=2,
        major_themes=[
            Level2GroundedTheme(title="Reported change", observation_ids=[f"l1obs:{'e' * 64}"])
        ],
        coverage=Level2SynthesisCoverage(
            packets_available=1,
            packets_included=1,
            packets_omitted=0,
            included_packet_keys=["packet:missing"],
            omitted_packet_keys=[],
            upstream_omitted_packet_count=0,
            upstream_omitted_item_count=0,
        ),
    )

    with pytest.raises(InterpretationPresentationError, match="unavailable Level 1"):
        grounded_observation_responses(interpretation, synthesis, [])
