import uuid

from corpusdelta.core.config import get_settings
from corpusdelta.models.comparison import Comparison
from corpusdelta.services.interpretation_identity import (
    deterministic_interpretation_input_fingerprint,
    requested_interpretation_fingerprint,
    resolved_interpretation_fingerprint,
)
from corpusdelta.services.ollama_models import ResolvedModel


def comparison() -> Comparison:
    return Comparison(
        id=uuid.uuid4(),
        source_document_id=uuid.uuid4(),
        target_document_id=uuid.uuid4(),
        algorithm_version=1,
        comparison_config_fingerprint="a" * 64,
        source_snapshot_fingerprint="b" * 64,
        target_snapshot_fingerprint="c" * 64,
    )


def test_deterministic_input_fingerprint_is_stable_and_comparison_bound() -> None:
    first = comparison()
    same = deterministic_interpretation_input_fingerprint(first)
    assert same == deterministic_interpretation_input_fingerprint(first)
    assert len(same) == 64

    second = comparison()
    assert deterministic_interpretation_input_fingerprint(second) != same


def test_requested_configuration_fingerprint_changes_with_semantic_setting() -> None:
    settings = get_settings()
    baseline = requested_interpretation_fingerprint(settings)
    changed = requested_interpretation_fingerprint(
        settings.model_copy(
            update={"analysis_prompt_version": settings.analysis_prompt_version + 1}
        )
    )
    assert baseline != changed


def test_requested_configuration_fingerprint_tracks_prompt_and_packet_versions() -> None:
    settings = get_settings()
    prompt_v7 = settings.model_copy(update={"analysis_prompt_version": 7})
    prompt_v8 = settings.model_copy(update={"analysis_prompt_version": 8})
    schema_v1 = settings.model_copy(update={"analysis_schema_version": 1})
    schema_v2 = settings.model_copy(update={"analysis_schema_version": 2})
    packet_v1 = settings.model_copy(update={"analysis_packet_format_version": 1})
    packet_v2 = settings.model_copy(update={"analysis_packet_format_version": 2})

    assert requested_interpretation_fingerprint(prompt_v7) != (
        requested_interpretation_fingerprint(prompt_v8)
    )
    assert requested_interpretation_fingerprint(schema_v1) != (
        requested_interpretation_fingerprint(schema_v2)
    )
    assert requested_interpretation_fingerprint(packet_v1) != (
        requested_interpretation_fingerprint(packet_v2)
    )
    assert (
        settings.analysis_schema_version
        == settings.model_copy(
            update={"analysis_prompt_version": 8, "analysis_packet_format_version": 2}
        ).analysis_schema_version
    )
    assert (
        settings.analysis_selection_version
        == settings.model_copy(
            update={"analysis_prompt_version": 8, "analysis_packet_format_version": 2}
        ).analysis_selection_version
    )


def test_resolved_configuration_fingerprint_binds_model_digest() -> None:
    settings = get_settings()
    first = resolved_interpretation_fingerprint(
        settings, ResolvedModel("gpt-oss:20b", "gpt-oss:20b", "a" * 64)
    )
    second = resolved_interpretation_fingerprint(
        settings, ResolvedModel("gpt-oss:20b", "gpt-oss:20b", "b" * 64)
    )
    assert first != second
