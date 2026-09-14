import hashlib
import json
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, cast

from corpusdelta.schemas.interpretation import (
    InterpretationClaim,
    InterpretationContradiction,
    Level2ObservationCatalogEntry,
    Level2PacketSummary,
    Level2SynthesisInput,
)

Level1Observation = InterpretationClaim | InterpretationContradiction
Level1ObservationKind = Literal["CLAIM", "CONTRADICTION"]
SubstantiveContradictionClassification = Literal[
    "APPARENT_TENSION",
    "APPARENT_CONTRADICTION",
    "INSUFFICIENT_EVIDENCE",
]


@dataclass(frozen=True)
class Level2ObservationAuthority:
    observation_id: str
    packet_key: str
    kind: Level1ObservationKind
    observation: Level1Observation


@dataclass(frozen=True)
class Level2ObservationProjection:
    catalog: tuple[Level2ObservationCatalogEntry, ...]
    authority_by_id: Mapping[str, Level2ObservationAuthority]


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def _observation_payload(observation: Level1Observation) -> dict[str, object]:
    return observation.model_dump(mode="json")


def _observation_id(
    *,
    packet_key: str,
    kind: Level1ObservationKind,
    canonical_observation: str,
    duplicate_ordinal: int | None,
) -> str:
    identity: dict[str, object] = {
        "packet_key": packet_key,
        "kind": kind,
        "observation": json.loads(canonical_observation),
    }
    if duplicate_ordinal is not None:
        identity["duplicate_ordinal"] = duplicate_ordinal
    digest = hashlib.sha256(_canonical_json(identity).encode("utf-8")).hexdigest()
    return f"l1obs:{digest}"


def build_level2_observation_projection(
    packets: Sequence[Level2PacketSummary],
) -> Level2ObservationProjection:
    grouped: dict[tuple[str, Level1ObservationKind, str], list[Level1Observation]] = defaultdict(
        list
    )
    for packet in packets:
        for claim in packet.claims:
            grouped[
                (packet.packet_key, "CLAIM", _canonical_json(_observation_payload(claim)))
            ].append(claim)
        for contradiction in packet.contradictions:
            if contradiction.classification == "NONE":
                continue
            grouped[
                (
                    packet.packet_key,
                    "CONTRADICTION",
                    _canonical_json(_observation_payload(contradiction)),
                )
            ].append(contradiction)

    catalog: list[Level2ObservationCatalogEntry] = []
    authority_by_id: dict[str, Level2ObservationAuthority] = {}
    for (packet_key, kind, canonical), observations in sorted(grouped.items()):
        duplicate_count = len(observations)
        for ordinal in range(duplicate_count):
            observation = observations[ordinal]
            observation_id = _observation_id(
                packet_key=packet_key,
                kind=kind,
                canonical_observation=canonical,
                duplicate_ordinal=ordinal if duplicate_count > 1 else None,
            )
            classification = (
                cast(SubstantiveContradictionClassification, observation.classification)
                if isinstance(observation, InterpretationContradiction)
                else None
            )
            catalog.append(
                Level2ObservationCatalogEntry(
                    observation_id=observation_id,
                    packet_key=packet_key,
                    kind=kind,
                    statement=observation.statement,
                    contradiction_classification=classification,
                )
            )
            authority_by_id[observation_id] = Level2ObservationAuthority(
                observation_id=observation_id,
                packet_key=packet_key,
                kind=kind,
                observation=observation,
            )

    catalog.sort(key=lambda item: item.observation_id)
    return Level2ObservationProjection(tuple(catalog), authority_by_id)


def count_substantive_observations(packets: Sequence[Level2PacketSummary]) -> int:
    """Count validated substantive Level 1 observations (claims + non-NONE contradictions)."""

    return sum(
        len(packet.claims)
        + sum(1 for item in packet.contradictions if item.classification != "NONE")
        for packet in packets
    )


def model_facing_observation_catalog(
    synthesis_input: Level2SynthesisInput,
) -> list[dict[str, object]]:
    """Project the bounded catalog into the only data the grouping model needs.

    Packet keys, coverage, deterministic summaries, evidence, and numeric facts are
    deliberately excluded: the model groups statements by ID and owns nothing else.
    """

    catalog: list[dict[str, object]] = []
    for item in synthesis_input.observation_catalog:
        entry: dict[str, object] = {
            "observation_id": item.observation_id,
            "kind": item.kind,
            "statement": item.statement,
        }
        if item.contradiction_classification is not None:
            entry["contradiction_classification"] = item.contradiction_classification
        catalog.append(entry)
    return catalog
