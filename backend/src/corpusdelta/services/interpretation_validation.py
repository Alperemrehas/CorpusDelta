import re
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from corpusdelta.core.config import Settings
from corpusdelta.schemas.interpretation import (
    AnalysisPacket,
    InterpretationClaim,
    InterpretationContradiction,
    Level1PacketInterpretation,
    Level2ComparisonSynthesis,
    Level2GroundedTheme,
    Level2SynthesisInput,
    NumericFact,
    PacketEvidence,
)
from corpusdelta.services.interpretation_numeric_policy import (
    NumericKind,
    NumericToken,
    extract_numeric_tokens,
    has_quantitative_suffix,
    render_authoritative_numeric_value,
    structural_reference_tokens,
    uncited_numeric_literals,
)
from corpusdelta.services.interpretation_substantive import has_substantive_level1_input

_INCREASE_RE = re.compile(
    r"\b(?:increase(?:d|s|ing)?|rise|rises|rose|rising|gain(?:ed|s|ing)?|grew)\b",
    re.IGNORECASE,
)
_DECREASE_RE = re.compile(
    r"\b(?:decrease(?:d|s|ing)?|fall(?:s|ing)?|fell|loss|losses|lost|drop(?:ped|s|ping)?)\b",
    re.IGNORECASE,
)
_VALUE_PATTERN = (
    r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
    r"(?:\s*(?:%|percent|percentage\s+points?|pp))?"
)
_FROM_TO_RE = re.compile(
    rf"\bfrom\s+(?P<source>{_VALUE_PATTERN})\s+to\s+(?P<target>{_VALUE_PATTERN})",
    re.IGNORECASE,
)
_BY_RE = re.compile(rf"\bby\s+(?P<magnitude>{_VALUE_PATTERN})", re.IGNORECASE)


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
            self._validate_headline_numeric_literals(
                headline=output.headline,
                evidence=packet.evidence,
            )
        )
        issues.extend(
            self._validate_uncited_metadata_numeric_literals(
                headline=None,
                uncertainties=output.uncertainties,
                limitations=output.limitations,
            )
        )

        if issues:
            raise InterpretationValidationError(issues)
        return output

    def _validate_headline_numeric_literals(
        self,
        *,
        headline: str,
        evidence: Sequence[PacketEvidence],
    ) -> list[str]:
        """Headlines stay qualitative, but may name the structure the packet covers.

        A Level 1 headline summarizes exactly one packet, so the packet's evidence is its
        citation scope. A structural reference (``Section 3``, ``3.12``) that is explicitly
        marked or typed as a heading/path in that evidence, and appears there verbatim, is a
        label rather than a quantitative literal. Every other numeric literal is rejected.
        """

        tokens = extract_numeric_tokens(headline)
        if not tokens:
            return []
        structural_spans = {
            (token.start, token.end) for token in structural_reference_tokens(headline)
        }
        contains_directional_language = bool(
            _INCREASE_RE.search(headline) or _DECREASE_RE.search(headline)
        )
        uncited: list[str] = []
        for token in tokens:
            explicitly_structural = (token.start, token.end) in structural_spans
            typed_structural = (
                token.kind == NumericKind.NUMBER
                and not contains_directional_language
                and not has_quantitative_suffix(headline, token)
                and self._structural_reference_is_typed(token.raw, evidence)
            )
            if (
                explicitly_structural or typed_structural
            ) and self._structural_reference_is_grounded(token.raw, evidence):
                continue
            uncited.append(token.raw)
        if not uncited:
            return []
        rendered = ", ".join(repr(literal) for literal in uncited[:5])
        return [
            f"headline contains uncited numeric literal(s) {rendered}; "
            "put quantitative facts only in cited claims or contradictions"
        ]

    def validate_level2(
        self,
        synthesis_input: Level2SynthesisInput,
        output: Level2ComparisonSynthesis,
        *,
        evidence_by_id: Mapping[uuid.UUID, PacketEvidence],
        numeric_facts_by_id: Mapping[str, NumericFact],
    ) -> Level2ComparisonSynthesis:
        """Enforce the schema-v2 grounded trust invariant.

        Validated substantive Level 1 observations exist -> Level 2 returns >= 1 theme ->
        each theme references >= 1 supplied observation ID -> every ID resolves exactly to
        validated Level 1 authority -> no new factual, numeric, or evidence authority ->
        READY. Legacy schema-v1 syntheses are read-only and are never validated here.
        """

        issues: list[str] = []
        if output.schema_version < 2:
            issues.append("Grounded Level 2 synthesis requires schema version 2 or later")
        if output.schema_version != self.settings.analysis_schema_version:
            issues.append("schema_version does not match the configured analysis schema version")
        if output.coverage != synthesis_input.coverage:
            issues.append("Level 2 coverage does not match the authoritative synthesis input")

        level1_observations: list[InterpretationClaim | InterpretationContradiction] = []
        for packet in synthesis_input.packets:
            level1_observations.extend(packet.claims)
            level1_observations.extend(packet.contradictions)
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

        # Level 2 never authors factual observations: inherited authority flows through IDs.
        if output.claims:
            issues.append("Level 2 schema-v2 claims must remain empty")
        if output.contradictions:
            issues.append("Level 2 schema-v2 contradictions must remain empty")

        substantive_input = has_substantive_level1_input(synthesis_input)
        if substantive_input and not output.major_themes:
            issues.append("Level 2 substantive synthesis requires at least one grounded theme")
        if not substantive_input and output.major_themes:
            issues.append("Level 2 themes cannot exist without substantive Level 1 observations")

        catalog_ids = {item.observation_id for item in synthesis_input.observation_catalog}
        theme_titles: list[str] = []
        for index, theme in enumerate(output.major_themes):
            if not isinstance(theme, Level2GroundedTheme):
                issues.append(f"major_themes[{index}] must use schema-v2 grounded theme format")
                continue
            theme_titles.append(theme.title)
            if not theme.observation_ids:
                issues.append(
                    f"major_themes[{index}] must reference at least one validated Level 1 "
                    "observation"
                )
                continue
            if len(theme.observation_ids) != len(set(theme.observation_ids)):
                issues.append(f"major_themes[{index}] contains duplicate observation IDs")
            if set(theme.observation_ids) - catalog_ids:
                issues.append(
                    f"major_themes[{index}] references observations outside the validated "
                    "Level 1 catalog"
                )

        issues.extend(
            self._validate_uncited_metadata_numeric_literals(
                headline=output.headline,
                major_themes=theme_titles,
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
        issues.extend(
            self._validate_numeric_semantics(
                label=label,
                statement=statement,
                facts=selected_facts,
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
            issues.extend(
                self._validate_numeric_semantics(
                    label=f"{label}.caveat",
                    statement=caveat,
                    facts=selected_facts,
                )
            )
        return issues

    def _validate_uncited_metadata_numeric_literals(
        self,
        *,
        headline: str | None,
        major_themes: Sequence[str] = (),
        uncertainties: Sequence[str],
        limitations: Sequence[str],
    ) -> list[str]:
        fields = [
            *(() if headline is None else (("headline", headline),)),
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
        structural_by_span = {
            (token.start, token.end): token for token in structural_reference_tokens(statement)
        }
        contains_directional_language = bool(
            _INCREASE_RE.search(statement) or _DECREASE_RE.search(statement)
        )
        authoritative_magnitude_spans = self._authoritative_magnitude_spans(statement, facts)
        by_magnitude_spans = self._by_magnitude_spans(statement)

        issues: list[str] = []
        for token in tokens:
            explicitly_structural = (token.start, token.end) in structural_by_span
            typed_structural = (
                token.kind == NumericKind.NUMBER
                and not contains_directional_language
                and not has_quantitative_suffix(statement, token)
                and self._structural_reference_is_typed(token.raw, evidence)
            )
            if explicitly_structural or typed_structural:
                if self._structural_reference_is_grounded(token.raw, evidence):
                    continue
                issues.append(
                    f"{label} contains uncited structural reference {token.raw!r}; "
                    "copy structural references only from cited evidence"
                )
                continue
            if (token.start, token.end) in authoritative_magnitude_spans:
                continue
            if token.kind == NumericKind.NUMBER and token.value in page_numbers | years:
                continue
            if any(
                token.value == candidate.value and token.kind == candidate.kind
                for candidate in allowed
            ):
                continue
            if (token.start, token.end) in by_magnitude_spans:
                issues.append(
                    f"{label} contains unauthorized change magnitude {token.raw!r}; the value "
                    "is not explicitly present in cited deterministic numeric authority; remove "
                    "it or use an authorized source, target, or delta value without recalculating"
                )
            else:
                issues.append(
                    f"{label} contains unsupported numeric literal {token.raw!r}; cite the "
                    "authoritative numeric fact and preserve its explicitly supplied value/unit"
                )
        return issues

    @staticmethod
    def _by_magnitude_spans(statement: str) -> set[tuple[int, int]]:
        spans: set[tuple[int, int]] = set()
        for match in _BY_RE.finditer(statement):
            tokens = extract_numeric_tokens(match.group("magnitude"))
            if len(tokens) != 1:
                continue
            token = tokens[0]
            start = match.start("magnitude")
            spans.add((start + token.start, start + token.end))
        return spans

    @classmethod
    def _authoritative_magnitude_spans(
        cls,
        statement: str,
        facts: Sequence[NumericFact],
    ) -> set[tuple[int, int]]:
        spans: set[tuple[int, int]] = set()
        for match in _BY_RE.finditer(statement):
            tokens = extract_numeric_tokens(match.group("magnitude"))
            if len(tokens) != 1 or not any(
                cls._token_matches_delta_magnitude(tokens[0], fact) for fact in facts
            ):
                continue
            token = tokens[0]
            start = match.start("magnitude") + token.start
            spans.add((start, match.start("magnitude") + token.end))
        return spans

    def _validate_numeric_semantics(
        self,
        *,
        label: str,
        statement: str,
        facts: Sequence[NumericFact],
    ) -> list[str]:
        directions = {
            direction
            for direction, pattern in (("increase", _INCREASE_RE), ("decrease", _DECREASE_RE))
            if pattern.search(statement)
        }
        from_to = _FROM_TO_RE.search(statement)
        by = _BY_RE.search(statement)
        if not directions and from_to is None and by is None:
            return []
        if not facts:
            return []  # Numeric-literal validation supplies the authoritative-boundary issue.
        if len(directions) > 1:
            return [f"{label} contains conflicting increase/decrease language"]

        candidates = list(facts)
        if from_to is not None:
            source_token = self._single_numeric_token(from_to.group("source"))
            target_token = self._single_numeric_token(from_to.group("target"))
            if source_token is None or target_token is None:
                return [f"{label} has an invalid source/target numeric phrase"]
            ordered = [
                fact
                for fact in candidates
                if self._token_matches_fact_value(source_token, fact, source=True)
                and self._token_matches_fact_value(target_token, fact, source=False)
            ]
            reversed_facts = [
                fact
                for fact in candidates
                if self._token_matches_fact_value(source_token, fact, source=False)
                and self._token_matches_fact_value(target_token, fact, source=True)
            ]
            if len(ordered) != 1:
                if len(reversed_facts) == 1:
                    fact = reversed_facts[0]
                    return [
                        f"{label} reverses source/target ordering for numeric fact "
                        f"{fact.numeric_fact_id}; expected {fact.source_value} to "
                        f"{fact.target_value}"
                    ]
                return [
                    f"{label} source/target phrase cannot be bound unambiguously to one "
                    "cited numeric fact"
                ]
            candidates = ordered

        if by is not None:
            magnitude = self._single_numeric_token(by.group("magnitude"))
            if magnitude is None:
                return [f"{label} has an invalid delta-magnitude phrase"]
            magnitude_matches = [
                fact for fact in candidates if self._token_matches_delta_magnitude(magnitude, fact)
            ]
            if len(magnitude_matches) != 1:
                return [
                    f"{label} change magnitude {magnitude.raw!r} is not explicitly and "
                    "unambiguously bound to one cited numeric fact; remove unauthorized derived "
                    "values or use that fact's supplied source, target, or change representation"
                ]
            candidates = magnitude_matches

        if len(candidates) != 1:
            return [
                f"{label} directional language cannot be bound unambiguously to one cited "
                "numeric fact"
            ]

        fact = candidates[0]
        delta = self._decimal(fact.absolute_delta)
        if delta is None:
            return [f"{label} cites numeric fact {fact.numeric_fact_id} with an invalid delta"]
        authoritative_direction = "increase" if delta > 0 else "decrease" if delta < 0 else "none"
        if directions:
            stated_direction = next(iter(directions))
            if authoritative_direction == "none":
                return [
                    f"{label} describes an {stated_direction} for numeric fact "
                    f"{fact.numeric_fact_id}, but the authoritative delta is zero"
                ]
            if stated_direction != authoritative_direction:
                return [
                    f"{label} contradicts numeric fact {fact.numeric_fact_id}: authoritative "
                    f"direction is {authoritative_direction} from {fact.source_value} to "
                    f"{fact.target_value} with signed delta {fact.absolute_delta}"
                ]
        return []

    @staticmethod
    def _single_numeric_token(value: str) -> NumericToken | None:
        tokens = extract_numeric_tokens(value)
        return tokens[0] if len(tokens) == 1 else None

    @staticmethod
    def _token_matches_fact_value(
        token: NumericToken,
        fact: NumericFact,
        *,
        source: bool,
    ) -> bool:
        raw = fact.source_raw if source else fact.target_raw
        value = fact.source_value if source else fact.target_value
        return token.kind == InterpretationOutputValidator._raw_value_kind(raw) and (
            token.value == InterpretationOutputValidator._decimal(value)
        )

    @staticmethod
    def _token_matches_delta_magnitude(token: NumericToken, fact: NumericFact) -> bool:
        if token.value < 0:
            return False
        values = InterpretationOutputValidator._explicit_change_values(fact, token.kind)
        return token.value in {abs(value) for value in values}

    @staticmethod
    def _explicit_change_values(fact: NumericFact, kind: NumericKind) -> set[Decimal]:
        """Return only change representations explicitly persisted in NumericFact authority."""

        if kind == NumericKind.NUMBER:
            delta = InterpretationOutputValidator._decimal(fact.absolute_delta)
            return {delta} if delta is not None else set()
        if kind == NumericKind.PERCENT and fact.relative_percentage_change is not None:
            exact = InterpretationOutputValidator._decimal(fact.relative_percentage_change)
            canonical = render_authoritative_numeric_value(
                fact.relative_percentage_change, NumericKind.PERCENT
            ).value
            return {value for value in (exact, canonical) if value is not None}
        if kind == NumericKind.PERCENTAGE_POINT and fact.percentage_point_delta is not None:
            exact = InterpretationOutputValidator._decimal(fact.percentage_point_delta)
            canonical = render_authoritative_numeric_value(
                fact.percentage_point_delta, NumericKind.PERCENTAGE_POINT
            ).value
            return {value for value in (exact, canonical) if value is not None}
        return set()

    @staticmethod
    def _decimal(value: str) -> Decimal | None:
        try:
            parsed = Decimal(value.replace(",", ""))
        except InvalidOperation:
            return None
        return parsed if parsed.is_finite() else None

    @staticmethod
    def _structural_reference_is_grounded(
        reference: str,
        evidence: Iterable[PacketEvidence],
    ) -> bool:
        boundary = re.compile(rf"(?<![\d.]){re.escape(reference)}(?![\d.])")
        return any(
            boundary.search(authority_value)
            for item in evidence
            for authority_value in InterpretationOutputValidator._authority_strings(
                [*item.doc_item_refs, item.locator, item.snapshot]
            )
        )

    @staticmethod
    def _structural_reference_is_typed(
        reference: str,
        evidence: Iterable[PacketEvidence],
    ) -> bool:
        boundary = re.compile(rf"(?<![\d.]){re.escape(reference)}(?![\d.])")
        structural_keys = re.compile(
            r"(?:heading|path|section|subsection|clause|paragraph|chapter|table|figure|"
            r"appendix|item|reference)",
            re.IGNORECASE,
        )
        for item in evidence:
            for authority in (item.locator, item.snapshot):
                for key, value in authority.items():
                    if structural_keys.search(str(key)) and any(
                        boundary.search(text)
                        for text in InterpretationOutputValidator._authority_strings(value)
                    ):
                        return True
        return False

    @staticmethod
    def _authority_strings(value: Any) -> Iterable[str]:
        if isinstance(value, str):
            yield value
        elif isinstance(value, Mapping):
            for key, item in value.items():
                yield str(key)
                yield from InterpretationOutputValidator._authority_strings(item)
        elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            for item in value:
                yield from InterpretationOutputValidator._authority_strings(item)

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
