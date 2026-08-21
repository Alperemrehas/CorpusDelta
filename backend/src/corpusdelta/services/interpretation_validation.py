import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from corpusdelta.core.config import Settings
from corpusdelta.schemas.interpretation import (
    AnalysisPacket,
    InterpretationClaim,
    InterpretationContradiction,
    Level1PacketInterpretation,
    Level2ComparisonSynthesis,
    Level2SynthesisInput,
    NumericFact,
    PacketEvidence,
)
from corpusdelta.services.interpretation_numeric_policy import (
    NumericKind,
    NumericToken,
    extract_numeric_tokens,
    render_authoritative_numeric_value,
    uncited_numeric_literals,
)


class InterpretationValidationError(RuntimeError):
    """Structured model output violated packet evidence/numeric boundaries."""

    def __init__(self, issues: Sequence[str]) -> None:
        normalized = tuple(dict.fromkeys(issue.strip() for issue in issues if issue.strip()))
        if not normalized:
            normalized = ("Interpretation output failed validation",)
        self.issues = normalized
        super().__init__("; ".join(normalized))


@dataclass(frozen=True)
class _AllowedNumeric:
    value: Decimal
    kind: NumericKind


class InterpretationOutputValidator:
    """Validate Level 1 and Level 2 outputs against deterministic evidence boundaries."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def validate_level1(
        self,
        packet: AnalysisPacket,
        output: Level1PacketInterpretation,
        *,
        allowed_years: Sequence[int] = (),
    ) -> Level1PacketInterpretation:
        issues: list[str] = []
        if output.schema_version != self.settings.analysis_schema_version:
            issues.append("schema_version does not match the configured analysis schema version")
        if output.packet_key != packet.packet_key:
            issues.append("packet_key does not match the supplied analysis packet")

        evidence_by_id = {item.id: item for item in packet.evidence}
        numeric_by_id = {item.numeric_fact_id: item for item in packet.numeric_facts}
        allowed_item_ids = set(packet.included_comparison_item_ids)
        allowed_evidence_ids = set(packet.allowed_evidence_ids)
        allowed_numeric_ids = set(packet.numeric_fact_ids)

        if allowed_evidence_ids != set(evidence_by_id):
            issues.append("packet evidence whitelist does not match packet evidence payload")
        if allowed_numeric_ids != set(numeric_by_id):
            issues.append("packet numeric-fact whitelist does not match packet numeric payload")

        for index, claim in enumerate(output.claims):
            issues.extend(
                self._validate_observation(
                    label=f"claim[{index}]",
                    statement=claim.statement,
                    caveat=claim.caveat,
                    comparison_item_ids=claim.comparison_item_ids,
                    evidence_ids=claim.evidence_ids,
                    numeric_fact_ids=claim.numeric_fact_ids,
                    allowed_item_ids=allowed_item_ids,
                    allowed_evidence_ids=allowed_evidence_ids,
                    allowed_numeric_ids=allowed_numeric_ids,
                    evidence_by_id=evidence_by_id,
                    numeric_by_id=numeric_by_id,
                    allowed_years=allowed_years,
                )
            )

        for index, contradiction in enumerate(output.contradictions):
            issues.extend(
                self._validate_observation(
                    label=f"contradiction[{index}]",
                    statement=contradiction.statement,
                    caveat=contradiction.caveat,
                    comparison_item_ids=contradiction.comparison_item_ids,
                    evidence_ids=contradiction.evidence_ids,
                    numeric_fact_ids=contradiction.numeric_fact_ids,
                    allowed_item_ids=allowed_item_ids,
                    allowed_evidence_ids=allowed_evidence_ids,
                    allowed_numeric_ids=allowed_numeric_ids,
                    evidence_by_id=evidence_by_id,
                    numeric_by_id=numeric_by_id,
                    allowed_years=allowed_years,
                )
            )

        issues.extend(
            self._validate_uncited_metadata_numeric_literals(
                headline=output.headline,
                uncertainties=output.uncertainties,
                limitations=output.limitations,
            )
        )

        if issues:
            raise InterpretationValidationError(issues)
        return output

    def validate_level2(
        self,
        synthesis_input: Level2SynthesisInput,
        output: Level2ComparisonSynthesis,
        *,
        evidence_by_id: Mapping[uuid.UUID, PacketEvidence],
        numeric_facts_by_id: Mapping[str, NumericFact],
    ) -> Level2ComparisonSynthesis:
        issues: list[str] = []
        if output.schema_version != self.settings.analysis_schema_version:
            issues.append("schema_version does not match the configured analysis schema version")
        if output.coverage != synthesis_input.coverage:
            issues.append("Level 2 coverage does not match the authoritative synthesis input")

        level1_observations: list[InterpretationClaim | InterpretationContradiction] = []
        for packet in synthesis_input.packets:
            level1_observations.extend(packet.claims)
            level1_observations.extend(packet.contradictions)
        allowed_item_ids = {
            item_id
            for observation in level1_observations
            for item_id in observation.comparison_item_ids
        }
        allowed_evidence_ids = {
            evidence_id
            for observation in level1_observations
            for evidence_id in observation.evidence_ids
        }
        allowed_numeric_ids = {
            numeric_id
            for observation in level1_observations
            for numeric_id in observation.numeric_fact_ids
        }

        if set(evidence_by_id) != allowed_evidence_ids:
            issues.append("Level 2 evidence provenance does not match validated Level 1 citations")
        if set(numeric_facts_by_id) != allowed_numeric_ids:
            issues.append("Level 2 numeric provenance does not match validated Level 1 citations")

        inherited_substantive_count = sum(
            len(packet.claims)
            + sum(
                1
                for contradiction in packet.contradictions
                if contradiction.classification != "NONE"
            )
            for packet in synthesis_input.packets
        )
        output_substantive_count = len(output.claims) + sum(
            1 for contradiction in output.contradictions if contradiction.classification != "NONE"
        )
        if inherited_substantive_count > 0 and output_substantive_count == 0:
            issues.append(
                "Level 2 synthesis omitted all grounded observations despite substantive "
                "validated Level 1 input"
            )
        if output_substantive_count > 0 and not output.major_themes:
            issues.append("Level 2 substantive synthesis requires at least one major theme")

        for index, claim in enumerate(output.claims):
            issues.extend(
                self._validate_observation(
                    label=f"level2.claim[{index}]",
                    statement=claim.statement,
                    caveat=claim.caveat,
                    comparison_item_ids=claim.comparison_item_ids,
                    evidence_ids=claim.evidence_ids,
                    numeric_fact_ids=claim.numeric_fact_ids,
                    allowed_item_ids=allowed_item_ids,
                    allowed_evidence_ids=allowed_evidence_ids,
                    allowed_numeric_ids=allowed_numeric_ids,
                    evidence_by_id=evidence_by_id,
                    numeric_by_id=numeric_facts_by_id,
                    allowed_years=(
                        synthesis_input.source_year,
                        synthesis_input.target_year,
                    ),
                )
            )

        for index, contradiction in enumerate(output.contradictions):
            issues.extend(
                self._validate_observation(
                    label=f"level2.contradiction[{index}]",
                    statement=contradiction.statement,
                    caveat=contradiction.caveat,
                    comparison_item_ids=contradiction.comparison_item_ids,
                    evidence_ids=contradiction.evidence_ids,
                    numeric_fact_ids=contradiction.numeric_fact_ids,
                    allowed_item_ids=allowed_item_ids,
                    allowed_evidence_ids=allowed_evidence_ids,
                    allowed_numeric_ids=allowed_numeric_ids,
                    evidence_by_id=evidence_by_id,
                    numeric_by_id=numeric_facts_by_id,
                    allowed_years=(
                        synthesis_input.source_year,
                        synthesis_input.target_year,
                    ),
                )
            )

        issues.extend(
            self._validate_uncited_metadata_numeric_literals(
                headline=output.headline,
                major_themes=output.major_themes,
                uncertainties=output.uncertainties,
                limitations=output.limitations,
            )
        )

        if issues:
            raise InterpretationValidationError(issues)
        return output

    def _validate_observation(
        self,
        *,
        label: str,
        statement: str,
        caveat: str | None,
        comparison_item_ids: Sequence[uuid.UUID],
        evidence_ids: Sequence[uuid.UUID],
        numeric_fact_ids: Sequence[str],
        allowed_item_ids: set[uuid.UUID],
        allowed_evidence_ids: set[uuid.UUID],
        allowed_numeric_ids: set[str],
        evidence_by_id: Mapping[uuid.UUID, PacketEvidence],
        numeric_by_id: Mapping[str, NumericFact],
        allowed_years: Sequence[int],
    ) -> list[str]:
        issues: list[str] = []
        cited_items = set(comparison_item_ids)
        cited_evidence = set(evidence_ids)
        cited_numeric = set(numeric_fact_ids)

        if len(cited_items) != len(comparison_item_ids):
            issues.append(f"{label} contains duplicate comparison_item_ids")
        if len(cited_evidence) != len(evidence_ids):
            issues.append(f"{label} contains duplicate evidence_ids")
        if len(cited_numeric) != len(numeric_fact_ids):
            issues.append(f"{label} contains duplicate numeric_fact_ids")

        unknown_items = cited_items - allowed_item_ids
        if unknown_items:
            issues.append(f"{label} cites comparison items outside the packet")
        unknown_evidence = cited_evidence - allowed_evidence_ids
        if unknown_evidence:
            issues.append(f"{label} cites evidence outside the packet whitelist")
        unknown_numeric = cited_numeric - allowed_numeric_ids
        if unknown_numeric:
            issues.append(f"{label} cites numeric facts outside the packet whitelist")

        for evidence_id in cited_evidence & allowed_evidence_ids:
            evidence = evidence_by_id[evidence_id]
            if evidence.comparison_item_id not in cited_items:
                issues.append(
                    f"{label} cites evidence that does not belong to a cited comparison item"
                )

        selected_facts = [
            numeric_by_id[numeric_id]
            for numeric_id in numeric_fact_ids
            if numeric_id in numeric_by_id
        ]
        for fact in selected_facts:
            if fact.comparison_item_id not in cited_items:
                issues.append(
                    f"{label} cites numeric fact {fact.numeric_fact_id} without its comparison item"
                )
            required_fact_evidence = set(fact.evidence_ids)
            if not required_fact_evidence.issubset(cited_evidence):
                issues.append(
                    f"{label} must cite all source/target evidence for numeric fact "
                    f"{fact.numeric_fact_id}"
                )

        selected_evidence = [
            evidence_by_id[evidence_id]
            for evidence_id in cited_evidence
            if evidence_id in evidence_by_id
        ]
        issues.extend(
            self._validate_numeric_literals(
                label=label,
                statement=statement,
                facts=selected_facts,
                evidence=selected_evidence,
                allowed_years=allowed_years,
            )
        )
        if caveat:
            issues.extend(
                self._validate_numeric_literals(
                    label=f"{label}.caveat",
                    statement=caveat,
                    facts=selected_facts,
                    evidence=selected_evidence,
                    allowed_years=allowed_years,
                )
            )
        return issues

    def _validate_uncited_metadata_numeric_literals(
        self,
        *,
        headline: str,
        major_themes: Sequence[str] = (),
        uncertainties: Sequence[str],
        limitations: Sequence[str],
    ) -> list[str]:
        fields = [
            ("headline", headline),
            *((f"major_themes[{index}]", value) for index, value in enumerate(major_themes)),
            *((f"uncertainties[{index}]", value) for index, value in enumerate(uncertainties)),
            *((f"limitations[{index}]", value) for index, value in enumerate(limitations)),
        ]
        issues: list[str] = []
        for label, value in fields:
            literals = uncited_numeric_literals(value)
            if literals:
                rendered = ", ".join(repr(literal) for literal in literals[:5])
                issues.append(
                    f"{label} contains uncited numeric literal(s) {rendered}; "
                    "put quantitative facts only in cited claims or contradictions"
                )
        return issues

    def _validate_numeric_literals(
        self,
        *,
        label: str,
        statement: str,
        facts: Sequence[NumericFact],
        evidence: Iterable[PacketEvidence],
        allowed_years: Sequence[int],
    ) -> list[str]:
        tokens = self._extract_numeric_tokens(statement)
        if not tokens:
            return []

        allowed = self._allowed_numeric_values(facts)
        page_numbers = {
            Decimal(page)
            for item in evidence
            for page in item.page_numbers
            if isinstance(page, int) and page >= 0
        }
        years = {Decimal(year) for year in allowed_years if 1 <= year <= 9999}

        issues: list[str] = []
        for token in tokens:
            if token.kind == NumericKind.NUMBER and token.value in page_numbers | years:
                continue
            if any(
                token.value == candidate.value and token.kind == candidate.kind
                for candidate in allowed
            ):
                continue
            issues.append(
                f"{label} contains unsupported numeric literal {token.raw!r}; "
                "cite the authoritative numeric fact and preserve its value/unit"
            )
        return issues

    @staticmethod
    def _extract_numeric_tokens(statement: str) -> list[NumericToken]:
        return extract_numeric_tokens(statement)

    @staticmethod
    def _allowed_numeric_values(facts: Sequence[NumericFact]) -> list[_AllowedNumeric]:
        allowed: list[_AllowedNumeric] = []
        for fact in facts:
            source_kind = InterpretationOutputValidator._raw_value_kind(fact.source_raw)
            target_kind = InterpretationOutputValidator._raw_value_kind(fact.target_raw)
            allowed.extend(
                InterpretationOutputValidator._decimal_candidate(fact.source_value, source_kind)
            )
            allowed.extend(
                InterpretationOutputValidator._decimal_candidate(fact.target_value, target_kind)
            )

            delta_kind = (
                NumericKind.PERCENTAGE_POINT
                if fact.percentage_point_delta is not None
                else NumericKind.NUMBER
            )
            allowed.extend(
                InterpretationOutputValidator._decimal_candidate(fact.absolute_delta, delta_kind)
            )
            if fact.relative_percentage_change is not None:
                allowed.extend(
                    InterpretationOutputValidator._decimal_candidate(
                        fact.relative_percentage_change, NumericKind.PERCENT
                    )
                )
                allowed.append(
                    _AllowedNumeric(
                        value=render_authoritative_numeric_value(
                            fact.relative_percentage_change, NumericKind.PERCENT
                        ).value,
                        kind=NumericKind.PERCENT,
                    )
                )
            if fact.percentage_point_delta is not None:
                allowed.extend(
                    InterpretationOutputValidator._decimal_candidate(
                        fact.percentage_point_delta, NumericKind.PERCENTAGE_POINT
                    )
                )
                allowed.append(
                    _AllowedNumeric(
                        value=render_authoritative_numeric_value(
                            fact.percentage_point_delta, NumericKind.PERCENTAGE_POINT
                        ).value,
                        kind=NumericKind.PERCENTAGE_POINT,
                    )
                )
        return allowed

    @staticmethod
    def _raw_value_kind(raw: object) -> NumericKind:
        if isinstance(raw, str) and raw.strip().endswith("%"):
            return NumericKind.PERCENT
        return NumericKind.NUMBER

    @staticmethod
    def _decimal_candidate(value: str, kind: NumericKind) -> list[_AllowedNumeric]:
        try:
            return [_AllowedNumeric(value=Decimal(value.replace(",", "")), kind=kind)]
        except InvalidOperation:
            return []
