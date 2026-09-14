import uuid

from corpusdelta.schemas.interpretation import (
    InterpretationClaim,
    InterpretationContradiction,
    Level2PacketSummary,
)
from corpusdelta.services.level2_observations import build_level2_observation_projection


def stable_uuid(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"corpusdelta-level2-observation:{name}")


def claim(statement: str = "Metric A increased for Entity A.") -> InterpretationClaim:
    return InterpretationClaim.model_validate(
        {
            "statement": statement,
            "comparison_item_ids": [stable_uuid("item-a")],
            "evidence_ids": [stable_uuid("evidence-a")],
            "numeric_fact_ids": ["numeric:entity-a:metric-a"],
            "confidence": "HIGH",
            "caveat": None,
        }
    )


def contradiction(
    classification: str = "APPARENT_TENSION",
) -> InterpretationContradiction:
    return InterpretationContradiction.model_validate(
        {
            "classification": classification,
            "statement": "Two validated observations are in tension.",
            "comparison_item_ids": [stable_uuid("item-b")],
            "evidence_ids": [stable_uuid("evidence-b")],
            "numeric_fact_ids": [],
            "confidence": "MEDIUM",
            "caveat": "The reports use different scopes.",
        }
    )


def packet(
    packet_key: str,
    *,
    claims: list[InterpretationClaim] | None = None,
    contradictions: list[InterpretationContradiction] | None = None,
) -> Level2PacketSummary:
    return Level2PacketSummary(
        packet_key=packet_key,
        sequence=1,
        priority=1,
        headline="Validated packet",
        assessment="MIXED",
        materiality="MEDIUM",
        claims=claims or [],
        contradictions=contradictions or [],
        uncertainties=[],
        limitations=[],
    )


def ids(packets: list[Level2PacketSummary]) -> list[str]:
    projection = build_level2_observation_projection(packets)
    return [item.observation_id for item in projection.catalog]


def test_observation_ids_are_independent_of_packet_and_observation_order() -> None:
    claim_a = claim()
    claim_b = claim("Metric B decreased for Entity B.")
    packet_a = packet("packet:a", claims=[claim_a, claim_b])
    packet_a_reordered = packet("packet:a", claims=[claim_b, claim_a])
    packet_b = packet("packet:b", contradictions=[contradiction()])

    expected = ids([packet_a, packet_b])

    assert ids([packet_b, packet_a]) == expected
    assert ids([packet_a_reordered, packet_b]) == expected


def test_observation_id_is_independent_of_input_mapping_key_order() -> None:
    forward = claim()
    reverse = InterpretationClaim.model_validate(
        {
            "caveat": None,
            "confidence": "HIGH",
            "numeric_fact_ids": ["numeric:entity-a:metric-a"],
            "evidence_ids": [stable_uuid("evidence-a")],
            "comparison_item_ids": [stable_uuid("item-a")],
            "statement": "Metric A increased for Entity A.",
        }
    )

    assert ids([packet("packet:a", claims=[forward])]) == ids(
        [packet("packet:a", claims=[reverse])]
    )


def test_observation_ids_are_content_bound() -> None:
    original = ids([packet("packet:a", claims=[claim()])])
    changed = ids([packet("packet:a", claims=[claim("Metric A decreased for Entity A.")])])

    assert changed != original


def test_exact_duplicate_ids_are_deterministic_after_canonical_sorting() -> None:
    duplicate_a = claim()
    duplicate_b = claim()

    first = ids([packet("packet:a", claims=[duplicate_a, duplicate_b])])
    second = ids([packet("packet:a", claims=[duplicate_b, duplicate_a])])

    assert first == second
    assert len(first) == 2
    assert len(set(first)) == 2


def test_none_contradiction_is_not_substantive_observation_authority() -> None:
    projection = build_level2_observation_projection(
        [packet("packet:a", contradictions=[contradiction("NONE")])]
    )

    assert projection.catalog == ()
    assert projection.authority_by_id == {}


def test_substantive_contradiction_retains_inherited_classification_and_caveat() -> None:
    inherited = contradiction()
    projection = build_level2_observation_projection(
        [packet("packet:a", contradictions=[inherited])]
    )

    assert len(projection.catalog) == 1
    catalog_item = projection.catalog[0]
    assert catalog_item.kind == "CONTRADICTION"
    assert catalog_item.contradiction_classification == "APPARENT_TENSION"
    authority = projection.authority_by_id[catalog_item.observation_id]
    assert authority.observation.caveat == "The reports use different scopes."
