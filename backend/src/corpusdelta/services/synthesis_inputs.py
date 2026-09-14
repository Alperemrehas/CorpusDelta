import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from corpusdelta.core.config import Settings
from corpusdelta.schemas.interpretation import (
    AnalysisPacket,
    InterpretationClaim,
    InterpretationContradiction,
    Level1PacketInterpretation,
    Level2PacketSummary,
    Level2SynthesisCoverage,
    Level2SynthesisInput,
    NumericFact,
    PacketBuildCoverage,
    PacketEvidence,
)
from corpusdelta.services.interpretation_validation import InterpretationOutputValidator
from corpusdelta.services.level2_observations import (
    Level2ObservationAuthority,
    build_level2_observation_projection,
    count_substantive_observations,
    model_facing_observation_catalog,
)


class SynthesisInputConstructionError(RuntimeError):
    pass


@dataclass(frozen=True)
class Level1SynthesisSource:
    packet: AnalysisPacket
    interpretation: Level1PacketInterpretation


@dataclass(frozen=True)
class Level2SynthesisContext:
    synthesis_input: Level2SynthesisInput
    evidence_by_id: Mapping[uuid.UUID, PacketEvidence]
    numeric_facts_by_id: Mapping[str, NumericFact]
    observations_by_id: Mapping[str, Level2ObservationAuthority]


class Level2SynthesisInputBuilder:
    """Build a bounded Level 2 input from already validated Level 1 results."""

    def __init__(
        self,
        settings: Settings,
        *,
        validator: InterpretationOutputValidator | None = None,
    ) -> None:
        self.settings = settings
        self.validator = validator or InterpretationOutputValidator(settings)

    def build(
        self,
        sources: Sequence[Level1SynthesisSource],
        *,
        source_year: int,
        target_year: int,
        deterministic_summary: dict[str, Any],
        packet_build_coverage: PacketBuildCoverage,
    ) -> Level2SynthesisContext:
        self._validate_years(source_year, target_year)
        if not sources:
            raise SynthesisInputConstructionError(
                "Level 2 synthesis requires at least one Level 1 packet result"
            )

        ordered = sorted(
            sources,
            key=lambda source: (
                source.packet.priority,
                source.packet.sequence,
                source.packet.packet_key,
            ),
        )
        self._validate_sources(
            ordered,
            source_year=source_year,
            target_year=target_year,
        )

        included = list(ordered)
        while included:
            context = self._build_context(
                ordered,
                included,
                source_year=source_year,
                target_year=target_year,
                deterministic_summary=deterministic_summary,
                packet_build_coverage=packet_build_coverage,
            )
            if (
                self._input_character_count(context.synthesis_input) <= self._max_characters
                and len(context.synthesis_input.observation_catalog)
                <= self.settings.analysis_synthesis_max_observations
            ):
                return context
            if len(included) == 1:
                break
            included.pop()

        raise SynthesisInputConstructionError(
            "The highest-priority Level 1 summary exceeds a configured synthesis input bound"
        )

    @property
    def _max_characters(self) -> int:
        # Level 2 consumes summaries rather than raw evidence packets. Reuse the existing
        # configured analysis input bound instead of introducing an unplanned hard-coded limit.
        return self.settings.analysis_packet_max_characters

    def _validate_sources(
        self,
        sources: Sequence[Level1SynthesisSource],
        *,
        source_year: int,
        target_year: int,
    ) -> None:
        seen_keys: set[str] = set()
        for source in sources:
            if source.packet.packet_key in seen_keys:
                raise SynthesisInputConstructionError(
                    f"Duplicate Level 1 packet key: {source.packet.packet_key}"
                )
            seen_keys.add(source.packet.packet_key)
            self.validator.validate_level1(
                source.packet,
                source.interpretation,
                allowed_years=(source_year, target_year),
            )

    def _build_context(
        self,
        ordered: Sequence[Level1SynthesisSource],
        included: Sequence[Level1SynthesisSource],
        *,
        source_year: int,
        target_year: int,
        deterministic_summary: dict[str, Any],
        packet_build_coverage: PacketBuildCoverage,
    ) -> Level2SynthesisContext:
        included_keys = [source.packet.packet_key for source in included]
        included_key_set = set(included_keys)
        omitted_keys = [
            source.packet.packet_key
            for source in ordered
            if source.packet.packet_key not in included_key_set
        ]
        packet_summaries = [self._packet_summary(source) for source in included]
        observation_projection = build_level2_observation_projection(packet_summaries)
        observations_available = count_substantive_observations(
            [self._packet_summary(source) for source in ordered]
        )
        observations_offered = len(observation_projection.catalog)
        observations_omitted = observations_available - observations_offered
        coverage = Level2SynthesisCoverage(
            packets_available=len(ordered),
            packets_included=len(included),
            packets_omitted=len(omitted_keys),
            included_packet_keys=included_keys,
            omitted_packet_keys=omitted_keys,
            upstream_omitted_packet_count=packet_build_coverage.omitted_packet_count,
            upstream_omitted_item_count=len(packet_build_coverage.omitted_item_ids),
            observations_available=observations_available,
            observations_offered=observations_offered,
            observations_omitted=observations_omitted,
            synthesis_scope=("BOUNDED" if omitted_keys or observations_omitted > 0 else "COMPLETE"),
        )
        synthesis_input = Level2SynthesisInput(
            schema_version=self.settings.analysis_schema_version,
            source_year=source_year,
            target_year=target_year,
            deterministic_summary=deterministic_summary,
            packet_build_coverage=packet_build_coverage,
            packets=packet_summaries,
            observation_catalog=list(observation_projection.catalog),
            coverage=coverage,
        )

        evidence_by_id: dict[uuid.UUID, PacketEvidence] = {}
        numeric_facts_by_id: dict[str, NumericFact] = {}
        for source in included:
            packet_evidence = {item.id: item for item in source.packet.evidence}
            packet_numeric = {item.numeric_fact_id: item for item in source.packet.numeric_facts}
            observations: list[InterpretationClaim | InterpretationContradiction] = []
            observations.extend(source.interpretation.claims)
            observations.extend(source.interpretation.contradictions)
            for observation in observations:
                for evidence_id in observation.evidence_ids:
                    evidence = packet_evidence[evidence_id]
                    existing_evidence = evidence_by_id.get(evidence_id)
                    if existing_evidence is not None and existing_evidence != evidence:
                        raise SynthesisInputConstructionError(
                            f"Conflicting evidence provenance for {evidence_id}"
                        )
                    evidence_by_id[evidence_id] = evidence
                for numeric_fact_id in observation.numeric_fact_ids:
                    numeric_fact = packet_numeric[numeric_fact_id]
                    existing_fact = numeric_facts_by_id.get(numeric_fact_id)
                    if existing_fact is not None and existing_fact != numeric_fact:
                        raise SynthesisInputConstructionError(
                            f"Conflicting numeric provenance for {numeric_fact_id}"
                        )
                    numeric_facts_by_id[numeric_fact_id] = numeric_fact

        return Level2SynthesisContext(
            synthesis_input=synthesis_input,
            evidence_by_id=evidence_by_id,
            numeric_facts_by_id=numeric_facts_by_id,
            observations_by_id=observation_projection.authority_by_id,
        )

    @staticmethod
    def _packet_summary(source: Level1SynthesisSource) -> Level2PacketSummary:
        result = source.interpretation
        return Level2PacketSummary(
            packet_key=source.packet.packet_key,
            sequence=source.packet.sequence,
            priority=source.packet.priority,
            headline=result.headline,
            assessment=result.assessment,
            materiality=result.materiality,
            claims=result.claims,
            contradictions=result.contradictions,
            uncertainties=result.uncertainties,
            limitations=result.limitations,
        )

    @staticmethod
    def _input_character_count(synthesis_input: Level2SynthesisInput) -> int:
        return len(
            json.dumps(
                model_facing_observation_catalog(synthesis_input),
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )

    @staticmethod
    def _validate_years(source_year: int, target_year: int) -> None:
        if source_year < 1 or target_year < 1:
            raise SynthesisInputConstructionError("Comparison years must be positive")
        if source_year >= target_year:
            raise SynthesisInputConstructionError(
                "Level 2 synthesis requires canonical older-to-newer temporal direction"
            )
