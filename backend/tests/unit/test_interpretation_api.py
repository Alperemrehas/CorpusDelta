import uuid
from typing import Self

from corpusdelta.core.config import get_settings
from corpusdelta.models.comparison import Comparison
from corpusdelta.models.interpretation import ComparisonInterpretation
from corpusdelta.services.analysis_llm import TransientAnalysisLLMError
from corpusdelta.services.interpretation_api import evaluate_currentness
from corpusdelta.services.interpretation_identity import (
    deterministic_interpretation_input_fingerprint,
    requested_interpretation_fingerprint,
)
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
