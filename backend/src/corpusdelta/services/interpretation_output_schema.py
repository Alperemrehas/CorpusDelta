from collections.abc import Sequence
from typing import Any

from corpusdelta.core.config import Settings
from corpusdelta.schemas.interpretation import (
    AnalysisPacket,
    Level1PacketInterpretation,
    Level2GroupedThemes,
    Level2SynthesisInput,
)
from corpusdelta.services.interpretation_substantive import has_substantive_level1_input

# Theme titles are grouping labels. Bounding their count keeps the grouping call small; the
# bound is a presentation limit, not an authority limit, because every observation stays
# resolvable through the persisted Level 1 packets regardless of how it is grouped.
LEVEL2_MAX_THEMES = 6
LEVEL2_THEME_TITLE_MAX_LENGTH = 120

# Grammar-safety rule: never emit the JSON Schema ``pattern`` keyword in a model-facing schema.
# Ollama's structured-output grammar silently drops the whole constraint when it meets an
# unsupported keyword, and the model then free-generates (wrong keys, trailing prose, token
# ceiling). Numeric-literal rules for headlines and theme titles are enforced by the validator
# and its bounded repair instead.
GRAMMAR_UNSAFE_SCHEMA_KEYWORDS = frozenset({"pattern"})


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


def _constrain_response_size(schema: dict[str, Any]) -> None:
    """Keep structured Level 1 analysis concise enough for the configured bounded generation."""

    properties = schema["properties"]
    properties["claims"].setdefault("maxItems", 4)
    properties["contradictions"].setdefault("maxItems", 2)
    for field_name in ("uncertainties", "limitations"):
        properties[field_name]["maxItems"] = 3
        properties[field_name]["items"]["maxLength"] = 300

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
    _constrain_response_size(schema)
    return schema


def level2_output_schema(
    settings: Settings,
    synthesis_input: Level2SynthesisInput,
) -> dict[str, Any]:
    """Model-facing schema-v2 Level 2 contract: grounded grouping only.

    The model emits ``{"major_themes": [{"title", "observation_ids"}]}`` and nothing else.
    Observation IDs are constrained to the exact bounded catalog built from validated
    Level 1 authority. Coverage, claims, contradictions, and schema version are
    deterministic envelope fields and are never requested from the model.
    """

    del settings  # Schema version is envelope data; the grouping contract has no version field.
    schema = Level2GroupedThemes.model_json_schema()
    catalog_ids = sorted(item.observation_id for item in synthesis_input.observation_catalog)

    theme = schema["$defs"]["Level2GroundedTheme"]
    theme["properties"]["title"]["maxLength"] = LEVEL2_THEME_TITLE_MAX_LENGTH
    observation_ids = theme["properties"]["observation_ids"]
    observation_ids["minItems"] = 1
    observation_ids["uniqueItems"] = True
    if catalog_ids:
        observation_ids["items"] = {"type": "string", "enum": catalog_ids}
        observation_ids["maxItems"] = len(catalog_ids)
    else:
        observation_ids["maxItems"] = 0

    themes = schema["properties"]["major_themes"]
    themes["items"] = {"$ref": "#/$defs/Level2GroundedTheme"}
    if has_substantive_level1_input(synthesis_input):
        themes["minItems"] = 1
        themes["maxItems"] = min(LEVEL2_MAX_THEMES, len(catalog_ids))
    else:
        themes["maxItems"] = 0
    return schema
