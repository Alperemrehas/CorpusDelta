import uuid
from collections.abc import Mapping, Sequence

from corpusdelta.schemas.interpretation import (
    InterpretationClaim,
    InterpretationContradiction,
    Level1PacketInterpretation,
    Level2ComparisonSynthesis,
    NumericFact,
    PacketEvidence,
)
from corpusdelta.services.interpretation_numeric_policy import uncited_numeric_literals

InterpretationObservation = InterpretationClaim | InterpretationContradiction


def _stable_unique[ValueT](values: Sequence[ValueT]) -> list[ValueT]:
    return list(dict.fromkeys(values))


def _qualitative_entries_without_numeric_literals(values: Sequence[str]) -> list[str]:
    """Drop invalid optional entries without rewriting model-authored text."""

    return [value for value in values if not uncited_numeric_literals(value)]


def _evidence_derived_numeric_fact_ids(
    observation: InterpretationObservation,
    *,
    evidence_by_id: Mapping[uuid.UUID, PacketEvidence],
    numeric_facts_by_id: Mapping[str, NumericFact],
) -> list[str]:
    """Derive facts only from their complete, unambiguous cited evidence set."""

    cited_evidence_ids = set(observation.evidence_ids)
    facts_by_evidence: dict[frozenset[uuid.UUID], list[NumericFact]] = {}
    for fact in numeric_facts_by_id.values():
        required_evidence_ids = frozenset(fact.evidence_ids)
        if not required_evidence_ids or not required_evidence_ids.issubset(cited_evidence_ids):
            continue
        resolved_evidence = [evidence_by_id.get(item_id) for item_id in required_evidence_ids]
        if any(item is None for item in resolved_evidence):
            continue
        required_evidence = [item for item in resolved_evidence if item is not None]
        if any(item.comparison_item_id != fact.comparison_item_id for item in required_evidence):
            continue
        if {item.side for item in required_evidence} != {"SOURCE", "TARGET"}:
            continue
        facts_by_evidence.setdefault(required_evidence_ids, []).append(fact)

    derived = [facts[0].numeric_fact_id for facts in facts_by_evidence.values() if len(facts) == 1]
    return sorted(derived)


def _normalized_numeric_fact_ids(
    observation: InterpretationObservation,
    *,
    evidence_by_id: Mapping[uuid.UUID, PacketEvidence],
    numeric_facts_by_id: Mapping[str, NumericFact],
) -> list[str]:
    return _stable_unique(
        [
            *observation.numeric_fact_ids,
            *_evidence_derived_numeric_fact_ids(
                observation,
                evidence_by_id=evidence_by_id,
                numeric_facts_by_id=numeric_facts_by_id,
            ),
        ]
    )


def _derived_comparison_item_ids(
    observation: InterpretationObservation,
    *,
    evidence_by_id: Mapping[uuid.UUID, PacketEvidence],
    numeric_facts_by_id: Mapping[str, NumericFact],
) -> list[uuid.UUID]:
    """Derive traceability metadata from authoritative cited references."""

    result: list[uuid.UUID] = []
    seen: set[uuid.UUID] = set()
    for evidence_id in observation.evidence_ids:
        evidence = evidence_by_id.get(evidence_id)
        if evidence is not None and evidence.comparison_item_id not in seen:
            result.append(evidence.comparison_item_id)
            seen.add(evidence.comparison_item_id)
    for numeric_fact_id in observation.numeric_fact_ids:
        numeric_fact = numeric_facts_by_id.get(numeric_fact_id)
        if numeric_fact is not None and numeric_fact.comparison_item_id not in seen:
            result.append(numeric_fact.comparison_item_id)
            seen.add(numeric_fact.comparison_item_id)
    return result


def _normalize_observations(
    observations: Sequence[InterpretationObservation],
    *,
    evidence_by_id: Mapping[uuid.UUID, PacketEvidence],
    numeric_facts_by_id: Mapping[str, NumericFact],
) -> list[InterpretationObservation]:
    return [
        normalized_observation.model_copy(
            update={
                "comparison_item_ids": _derived_comparison_item_ids(
                    normalized_observation,
                    evidence_by_id=evidence_by_id,
                    numeric_facts_by_id=numeric_facts_by_id,
                )
            }
        )
        for observation in observations
        for normalized_observation in (
            observation.model_copy(
                update={
                    "evidence_ids": _stable_unique(observation.evidence_ids),
                    "numeric_fact_ids": _normalized_numeric_fact_ids(
                        observation,
                        evidence_by_id=evidence_by_id,
                        numeric_facts_by_id=numeric_facts_by_id,
                    ),
                }
            ),
        )
    ]


def normalize_level1_traceability(
    output: Level1PacketInterpretation,
    *,
    evidence_by_id: Mapping[uuid.UUID, PacketEvidence],
    numeric_facts_by_id: Mapping[str, NumericFact],
) -> Level1PacketInterpretation:
    """Bind Level 1 comparison-item IDs to cited packet evidence and numeric facts."""

    return output.model_copy(
        update={
            "claims": _normalize_observations(
                output.claims,
                evidence_by_id=evidence_by_id,
                numeric_facts_by_id=numeric_facts_by_id,
            ),
            "contradictions": _normalize_observations(
                output.contradictions,
                evidence_by_id=evidence_by_id,
                numeric_facts_by_id=numeric_facts_by_id,
            ),
            "uncertainties": _qualitative_entries_without_numeric_literals(output.uncertainties),
            "limitations": _qualitative_entries_without_numeric_literals(output.limitations),
        }
    )


def normalize_level2_traceability(
    output: Level2ComparisonSynthesis,
    *,
    evidence_by_id: Mapping[uuid.UUID, PacketEvidence],
    numeric_facts_by_id: Mapping[str, NumericFact],
) -> Level2ComparisonSynthesis:
    """Bind Level 2 comparison-item IDs to inherited evidence and numeric facts."""

    return output.model_copy(
        update={
            "claims": _normalize_observations(
                output.claims,
                evidence_by_id=evidence_by_id,
                numeric_facts_by_id=numeric_facts_by_id,
            ),
            "contradictions": _normalize_observations(
                output.contradictions,
                evidence_by_id=evidence_by_id,
                numeric_facts_by_id=numeric_facts_by_id,
            ),
        }
    )
