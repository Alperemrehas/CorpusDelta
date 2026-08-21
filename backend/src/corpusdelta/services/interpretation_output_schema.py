from collections.abc import Sequence
from typing import Any

from corpusdelta.core.config import Settings
from corpusdelta.schemas.interpretation import (
    AnalysisPacket,
    Level1PacketInterpretation,
    Level2ComparisonSynthesis,
    Level2SynthesisInput,
)


def _string_values(values: Sequence[object]) -> list[str]:
    return sorted(str(value) for value in values)


def _constrain_observation_references(
    schema: dict[str, Any],
    *,
    comparison_item_ids: list[str],
    evidence_ids: list[str],
    numeric_fact_ids: list[str],
) -> None:
    definitions = schema["$defs"]
    for definition_name in ("InterpretationClaim", "InterpretationContradiction"):
        properties = definitions[definition_name]["properties"]

        item_refs = properties["comparison_item_ids"]
        item_refs["uniqueItems"] = True
        item_refs["items"] = {
            "type": "string",
            "format": "uuid",
            "enum": comparison_item_ids,
        }

        evidence_refs = properties["evidence_ids"]
        evidence_refs["uniqueItems"] = True
        evidence_refs["items"] = {
            "type": "string",
            "format": "uuid",
            "enum": evidence_ids,
        }

        numeric_refs = properties["numeric_fact_ids"]
        numeric_refs["uniqueItems"] = True
        if numeric_fact_ids:
            numeric_refs["items"] = {"type": "string", "enum": numeric_fact_ids}
        else:
            numeric_refs["maxItems"] = 0

    if not comparison_item_ids or not evidence_ids:
        schema["properties"]["claims"]["maxItems"] = 0
        schema["properties"]["contradictions"]["maxItems"] = 0


def _constrain_response_size(schema: dict[str, Any], *, level2: bool) -> None:
    """Keep structured analysis concise enough for the configured bounded generation."""

    properties = schema["properties"]
    properties["claims"].setdefault("maxItems", 8 if level2 else 4)
    properties["contradictions"].setdefault("maxItems", 4 if level2 else 2)
    for field_name in ("uncertainties", "limitations"):
        properties[field_name]["maxItems"] = 3
        properties[field_name]["items"]["maxLength"] = 300
    if level2:
        properties["major_themes"]["maxItems"] = 6
        properties["major_themes"]["items"]["maxLength"] = 300

    definitions = schema["$defs"]
    for definition_name in ("InterpretationClaim", "InterpretationContradiction"):
        observation = definitions[definition_name]["properties"]
        observation["comparison_item_ids"].setdefault("maxItems", 8)
        observation["evidence_ids"].setdefault("maxItems", 8)
        observation["numeric_fact_ids"].setdefault("maxItems", 8)


def level1_output_schema(settings: Settings, packet: AnalysisPacket) -> dict[str, Any]:
    """Bind model-facing Level 1 references to this exact deterministic packet."""

    schema = Level1PacketInterpretation.model_json_schema()
    schema["properties"]["schema_version"] = {
        "type": "integer",
        "const": settings.analysis_schema_version,
    }
    schema["properties"]["packet_key"] = {
        "type": "string",
        "const": packet.packet_key,
    }
    _constrain_observation_references(
        schema,
        comparison_item_ids=_string_values(packet.included_comparison_item_ids),
        evidence_ids=_string_values(packet.allowed_evidence_ids),
        numeric_fact_ids=sorted(packet.numeric_fact_ids),
    )
    _constrain_response_size(schema, level2=False)
    return schema


def level2_output_schema(
    settings: Settings,
    synthesis_input: Level2SynthesisInput,
) -> dict[str, Any]:
    """Bind Level 2 references to citations inherited from validated Level 1 output."""

    schema = Level2ComparisonSynthesis.model_json_schema()
    schema["properties"]["schema_version"] = {
        "type": "integer",
        "const": settings.analysis_schema_version,
    }
    schema["properties"]["coverage"] = {"const": synthesis_input.coverage.model_dump(mode="json")}

    comparison_item_ids: set[str] = set()
    evidence_ids: set[str] = set()
    numeric_fact_ids: set[str] = set()
    for packet in synthesis_input.packets:
        for claim in packet.claims:
            comparison_item_ids.update(str(item_id) for item_id in claim.comparison_item_ids)
            evidence_ids.update(str(item_id) for item_id in claim.evidence_ids)
            numeric_fact_ids.update(claim.numeric_fact_ids)
        for contradiction in packet.contradictions:
            comparison_item_ids.update(
                str(item_id) for item_id in contradiction.comparison_item_ids
            )
            evidence_ids.update(str(item_id) for item_id in contradiction.evidence_ids)
            numeric_fact_ids.update(contradiction.numeric_fact_ids)
    _constrain_observation_references(
        schema,
        comparison_item_ids=sorted(comparison_item_ids),
        evidence_ids=sorted(evidence_ids),
        numeric_fact_ids=sorted(numeric_fact_ids),
    )
    _constrain_response_size(schema, level2=True)
    return schema
