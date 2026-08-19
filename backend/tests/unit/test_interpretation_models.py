from sqlalchemy import inspect

from corpusdelta.models.interpretation import ComparisonInterpretation, InterpretationPacket


def test_interpretation_model_exposes_safe_replacement_fields() -> None:
    columns = {column.key for column in inspect(ComparisonInterpretation).columns}

    assert {
        "comparison_id",
        "is_current",
        "supersedes_interpretation_id",
        "status",
        "deterministic_input_fingerprint",
        "interpretation_config_fingerprint",
        "requested_model",
        "canonical_model",
        "model_digest",
        "synthesis",
        "metrics",
    } <= columns


def test_interpretation_packet_keeps_whitelisted_inputs() -> None:
    columns = {column.key for column in inspect(InterpretationPacket).columns}

    assert {
        "interpretation_id",
        "packet_key",
        "packet_type",
        "primary_comparison_item_id",
        "included_comparison_item_ids",
        "allowed_evidence_ids",
        "packet_input_fingerprint",
        "result",
    } <= columns
