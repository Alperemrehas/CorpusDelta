import hashlib
import json
from typing import Any

from corpusdelta.core.config import Settings
from corpusdelta.models.comparison import Comparison
from corpusdelta.services.ollama_models import ResolvedModel


def _fingerprint(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def deterministic_interpretation_input_fingerprint(comparison: Comparison) -> str:
    """Fingerprint the immutable deterministic M4 inputs consumed by M4B."""

    return _fingerprint(
        {
            "comparison_id": str(comparison.id),
            "comparison_type": comparison.comparison_type,
            "algorithm_version": comparison.algorithm_version,
            "comparison_config_fingerprint": comparison.comparison_config_fingerprint,
            "source_snapshot_fingerprint": comparison.source_snapshot_fingerprint,
            "target_snapshot_fingerprint": comparison.target_snapshot_fingerprint,
        }
    )


def requested_interpretation_configuration(settings: Settings) -> dict[str, Any]:
    """Configuration that determines an interpretation request before model resolution."""

    return {
        "requested_model": settings.ollama_analysis_model,
        "temperature": settings.analysis_temperature,
        "thinking_level": settings.analysis_think_level,
        "context_window": settings.analysis_context_window,
        "prompt_contract_version": settings.analysis_prompt_version,
        "output_schema_version": settings.analysis_schema_version,
        "packet_format_version": settings.analysis_packet_format_version,
        "selection_version": settings.analysis_selection_version,
        "packet_max_characters": settings.analysis_packet_max_characters,
        "packet_max_evidence": settings.analysis_packet_max_evidence,
        "packet_max_numeric_changes": settings.analysis_packet_max_numeric_changes,
        "max_packets": settings.analysis_max_packets,
        "packet_max_output_tokens": settings.analysis_packet_max_output_tokens,
        "synthesis_max_output_tokens": settings.analysis_synthesis_max_output_tokens,
        "synthesis_max_observations": settings.analysis_synthesis_max_observations,
        "repair_attempts": settings.analysis_repair_attempts,
    }


def requested_interpretation_fingerprint(settings: Settings) -> str:
    return _fingerprint(requested_interpretation_configuration(settings))


def resolved_interpretation_fingerprint(settings: Settings, model: ResolvedModel) -> str:
    payload = requested_interpretation_configuration(settings)
    payload["canonical_model"] = model.canonical_name
    payload["model_digest"] = model.digest
    return _fingerprint(payload)
