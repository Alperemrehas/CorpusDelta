"""Deterministic Evidence-Aware Answer Composer.

Organises one validated authority result into an AskAnswerBrief. It never selects
authority, changes scope, recomputes or reformats values, or characterises
significance; every string comes from authority-owned text and display fields.
"""

from collections.abc import Iterable, Sequence
from typing import Protocol

from corpusdelta.schemas.ask import (
    AskCitation,
    AskDeterministicFact,
    AskMultiEditionChangeRankingAnalysis,
    AskMultiEditionNumericAnalysis,
    AskMultiEditionPatternAnalysis,
    AskNumericTableAnalysis,
    AskResolvedScope,
)
from corpusdelta.schemas.ask_answer import (
    AskAnswerBrief,
    AskBriefBlock,
    AskBriefBlockItem,
    AskBriefBlockKind,
    AskBriefCoverage,
    AskBriefFinding,
    AskBriefReference,
    AskBriefShape,
    AskSalienceLabel,
)
from corpusdelta.schemas.ask_plan import AskAuthorityKind, AskPlan, AskPlanStatus

AnalysisType = (
    AskNumericTableAnalysis
    | AskMultiEditionChangeRankingAnalysis
    | AskMultiEditionNumericAnalysis
    | AskMultiEditionPatternAnalysis
    | None
)

MAX_KEY_FINDINGS = 5
MAX_BLOCK_ITEMS = 8
MAX_EVIDENCE_REFERENCES = 12
MAX_EVIDENCE_IDS = 30
EXCERPT_CHARS = 300
STATEMENT_CHARS = 400
DIRECT_ANSWER_CHARS = 1200

EXECUTION_FAILURE_MESSAGES: dict[AskAuthorityKind, str] = {
    AskAuthorityKind.DOCUMENT_EVIDENCE: (
        "No bounded document evidence supports an answer in the selected scope."
    ),
    AskAuthorityKind.STRUCTURED_TABLE: (
        "No matching structured table rows were found in the selected scope. "
        "Ask the question as a document question to search the report text."
    ),
    AskAuthorityKind.PAIRWISE_COMPARISON: (
        "The selected READY comparison contains no validated finding that matches the question."
    ),
    AskAuthorityKind.MULTI_EDITION_EVOLUTION: (
        "No deterministic structural lineage matches the question across the selected editions."
    ),
    AskAuthorityKind.NUMERIC_SERIES: (
        "No matching authoritative numeric series was found in the selected family and "
        "edition scope. This does not establish that the requested values are absent from "
        "the documents."
    ),
    AskAuthorityKind.PATTERN_ANALYSIS: (
        "No complete authoritative series matched the requested pattern across the selected "
        "editions."
    ),
    AskAuthorityKind.CHANGE_RANKING: (
        "No complete comparable authoritative series could be ranked for the requested metric."
    ),
}
_TREND_VERBS = {
    "INCREASING": "increased",
    "DECREASING": "decreased",
    "REVERSAL": "reversed direction",
    "INDETERMINATE": "showed no single direction",
}
_RANKING_TITLES = {
    "LARGEST_INCREASE": "largest increase",
    "LARGEST_DECREASE": "largest decrease",
    "LARGEST_ABSOLUTE_CHANGE": "largest absolute change",
}
_RANKING_SALIENCE = {
    "LARGEST_INCREASE": AskSalienceLabel.LARGEST_INCREASE,
    "LARGEST_DECREASE": AskSalienceLabel.LARGEST_DECREASE,
    "LARGEST_ABSOLUTE_CHANGE": AskSalienceLabel.LARGEST_ABSOLUTE_CHANGE,
}


class AuthorityResult(Protocol):
    """The subset of the executor result the composer reads."""

    scope: AskResolvedScope
    citations: list[AskCitation]
    facts: list[AskDeterministicFact]
    limitations: list[str]
    analysis: AnalysisType
    bounded: bool


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0]
    return f"{cut}…"


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


def _years_text(years: Sequence[int]) -> str:
    return ", ".join(str(year) for year in years) if years else "none"


class AskAnswerComposer:
    """Compose stable user-facing truth from one deterministic authority result."""

    # -- public ---------------------------------------------------------------------

    def compose(self, plan: AskPlan, authority: AuthorityResult) -> AskAnswerBrief:
        shape = self._shape(plan, authority)
        facts_by_id = {fact.fact_id: fact for fact in authority.facts}
        if not authority.citations:
            return self._empty(plan, authority, shape)
        if isinstance(authority.analysis, AskNumericTableAnalysis):
            return self._pairwise_table(plan, authority, authority.analysis, facts_by_id)
        if isinstance(authority.analysis, AskMultiEditionChangeRankingAnalysis):
            return self._ranking(plan, authority, authority.analysis, facts_by_id)
        if isinstance(authority.analysis, AskMultiEditionPatternAnalysis):
            return self._pattern(plan, authority, authority.analysis)
        if isinstance(authority.analysis, AskMultiEditionNumericAnalysis):
            return self._numeric_series(plan, authority, authority.analysis, facts_by_id)
        if shape == AskBriefShape.PAIRWISE_COMPARISON:
            return self._pairwise_findings(plan, authority)
        if shape == AskBriefShape.MULTI_EDITION_EVOLUTION:
            return self._evolution(plan, authority)
        if shape == AskBriefShape.STRUCTURED_TABLE:
            return self._structured(plan, authority)
        return self._document(plan, authority)

    def compose_plan_brief(self, plan: AskPlan, scope: AskResolvedScope) -> AskAnswerBrief:
        clarification = plan.status == AskPlanStatus.CLARIFICATION_REQUIRED
        message = plan.actionable_message or "The question cannot be executed as specified."
        return AskAnswerBrief(
            shape=AskBriefShape.CLARIFICATION if clarification else AskBriefShape.UNSUPPORTED,
            headline="Clarification needed" if clarification else "Not supported as asked",
            direct_answer=_clip(message, DIRECT_ANSWER_CHARS),
            coverage=AskBriefCoverage(
                editions_in_scope=list(scope.years),
                complete=None,
                summary="No retrieval, analysis, or model synthesis was run for this question.",
            ),
            limitations=[_clip(message, 300)],
        )

    # -- shape ------------------------------------------------------------------------

    @staticmethod
    def _shape(plan: AskPlan, authority: AuthorityResult) -> AskBriefShape:
        mapping = {
            AskAuthorityKind.DOCUMENT_EVIDENCE: AskBriefShape.DOCUMENT_EVIDENCE,
            AskAuthorityKind.STRUCTURED_TABLE: AskBriefShape.STRUCTURED_TABLE,
            AskAuthorityKind.PAIRWISE_COMPARISON: AskBriefShape.PAIRWISE_COMPARISON,
            AskAuthorityKind.MULTI_EDITION_EVOLUTION: AskBriefShape.MULTI_EDITION_EVOLUTION,
            AskAuthorityKind.NUMERIC_SERIES: AskBriefShape.NUMERIC_SERIES,
            AskAuthorityKind.PATTERN_ANALYSIS: AskBriefShape.PATTERN_ANALYSIS,
            AskAuthorityKind.CHANGE_RANKING: AskBriefShape.CHANGE_RANKING,
        }
        return mapping[plan.authority]

    # -- shared pieces ----------------------------------------------------------------

    @staticmethod
    def _limitations(authority: AuthorityResult) -> list[str]:
        analysis_limitations = getattr(authority.analysis, "limitations", None) or []
        return [
            _clip(item, 300) for item in _unique([*authority.limitations, *analysis_limitations])
        ][:12]

    @staticmethod
    def _evidence_ids(authority: AuthorityResult, preferred: Sequence[str] = ()) -> list[str]:
        known = {item.citation_id for item in authority.citations}
        ordered = [value for value in preferred if value in known]
        ordered.extend(item.citation_id for item in authority.citations)
        return _unique(ordered)[:MAX_EVIDENCE_IDS]

    @staticmethod
    def _citation_label(citation: AskCitation) -> str:
        parts = [citation.document_title or citation.authority_type.replace("_", " ").lower()]
        if citation.year is not None:
            parts.append(str(citation.year))
        side = (citation.structured_data or {}).get("side")
        if isinstance(side, str):
            parts.append(side)
        if citation.page_numbers:
            parts.append(f"p. {', '.join(str(page) for page in citation.page_numbers[:3])}")
        return _clip(" · ".join(parts), 200)

    def _evidence_block(
        self, authority: AuthorityResult, citation_ids: Sequence[str], title: str
    ) -> AskBriefBlock:
        by_id = {item.citation_id: item for item in authority.citations}
        selected = [by_id[value] for value in _unique(citation_ids) if value in by_id]
        # Canonical temporal direction: SOURCE evidence first, then TARGET.
        order = {"SOURCE": 0, "TARGET": 1}
        selected.sort(
            key=lambda item: (
                order.get(str((item.structured_data or {}).get("side")), 2),
                item.year or 0,
                item.citation_id,
            )
        )
        items = [
            AskBriefBlockItem(
                label=self._citation_label(item),
                detail=_clip(item.excerpt, EXCERPT_CHARS) if item.excerpt else None,
                years=[item.year] if item.year is not None else [],
                citation_ids=[item.citation_id],
            )
            for item in selected[:MAX_BLOCK_ITEMS]
        ]
        note = (
            f"{len(items)} of {len(selected)} evidence references shown"
            if len(selected) > len(items)
            else None
        )
        return AskBriefBlock(
            kind=AskBriefBlockKind.SOURCE_TARGET_EVIDENCE, title=title, items=items, note=note
        )

    @staticmethod
    def _represented_years(authority: AuthorityResult) -> list[int]:
        return sorted({item.year for item in authority.citations if item.year is not None})

    @staticmethod
    def _gap_findings(messages: Sequence[str], start: int) -> list[AskBriefFinding]:
        return [
            AskBriefFinding(
                finding_id=f"gap:{start + index}",
                statement=_clip(message, STATEMENT_CHARS),
                salience=[AskSalienceLabel.EVIDENCE_GAP],
            )
            for index, message in enumerate(messages)
        ]

    # -- empty --------------------------------------------------------------------------

    def _empty(
        self, plan: AskPlan, authority: AuthorityResult, shape: AskBriefShape
    ) -> AskAnswerBrief:
        message = EXECUTION_FAILURE_MESSAGES[plan.authority]
        limitations = self._limitations(authority)
        return AskAnswerBrief(
            shape=shape,
            headline="No supporting authority",
            direct_answer=_clip(message, DIRECT_ANSWER_CHARS),
            key_findings=self._gap_findings(limitations[:MAX_KEY_FINDINGS], 1),
            analysis_kind=authority.analysis.kind if authority.analysis is not None else None,
            coverage=AskBriefCoverage(
                editions_in_scope=list(authority.scope.years),
                complete=None,
                bounded=authority.bounded,
                summary=(
                    "The selected authority was executed and returned no matching evidence "
                    f"for editions {_years_text(authority.scope.years)}."
                ),
            ),
            limitations=_unique([*limitations, message])[:12],
        )

    # -- pairwise -----------------------------------------------------------------------

    def _pairwise_table(
        self,
        plan: AskPlan,
        authority: AuthorityResult,
        analysis: AskNumericTableAnalysis,
        facts_by_id: dict[str, AskDeterministicFact],
    ) -> AskAnswerBrief:
        table = next(
            (
                item
                for item in analysis.tables
                if item.table_item_id == analysis.selected_table_item_id
            ),
            analysis.tables[0],
        )
        findings: list[AskBriefFinding] = []
        seen_metrics: set[str] = set()
        for change in table.key_changes:
            if len(findings) >= MAX_KEY_FINDINGS:
                break
            first_for_metric = change.metric not in seen_metrics
            seen_metrics.add(change.metric)
            if first_for_metric:
                label = (
                    AskSalienceLabel.LARGEST_INCREASE
                    if change.direction == "INCREASED"
                    else AskSalienceLabel.LARGEST_DECREASE
                )
            else:
                label = AskSalienceLabel.NOTABLE_CHANGE
            fact = facts_by_id.get(change.fact_id)
            statement = (
                fact.statement
                if fact is not None
                else (
                    f"{change.display_label} · {change.metric}: {change.source_value} to "
                    f"{change.target_value} ({change.absolute_delta_display})."
                )
            )
            findings.append(
                AskBriefFinding(
                    finding_id=f"change:{change.fact_id}",
                    statement=_clip(statement, STATEMENT_CHARS),
                    salience=[label],
                    citation_ids=list(fact.citation_ids[:10]) if fact is not None else [],
                    fact_ids=[change.fact_id],
                )
            )
        gaps = [
            f"{metric} has no authoritative comparison in this table."
            for metric in table.unavailable_metrics
        ]
        findings.extend(self._gap_findings(gaps[: max(0, 6 - len(findings))], 1))

        blocks: list[AskBriefBlock] = []
        if table.key_changes:
            blocks.append(
                AskBriefBlock(
                    kind=AskBriefBlockKind.KEY_CHANGES,
                    title="Largest validated changes",
                    items=[
                        AskBriefBlockItem(
                            label=_clip(f"{change.display_label} · {change.metric}", 200),
                            detail=_clip(
                                f"{change.source_value} to {change.target_value}"
                                + (
                                    f" · {change.relative_percentage_change_display}"
                                    if change.relative_percentage_change_display
                                    else ""
                                )
                                + (
                                    f" · {change.percentage_point_delta_display}"
                                    if change.percentage_point_delta_display
                                    else ""
                                ),
                                600,
                            ),
                            value_display=_clip(change.absolute_delta_display, 80),
                            years=[analysis.source_year, analysis.target_year],
                            salience=[AskSalienceLabel.NOTABLE_CHANGE],
                            fact_ids=[change.fact_id],
                        )
                        for change in table.key_changes[:MAX_BLOCK_ITEMS]
                    ],
                    note=(
                        f"{MAX_BLOCK_ITEMS} of {len(table.key_changes)} key changes shown"
                        if len(table.key_changes) > MAX_BLOCK_ITEMS
                        else None
                    ),
                    reference=AskBriefReference(
                        analysis_kind=analysis.kind,
                        table_item_id=table.table_item_id,
                        fact_ids=[change.fact_id for change in table.key_changes[:25]],
                    ),
                )
            )
        direction_items = [
            AskBriefBlockItem(
                label=_clip(metric, 200),
                detail=(
                    f"{table.coverage.increase_counts.get(metric, 0)} rows increased · "
                    f"{table.coverage.decrease_counts.get(metric, 0)} rows decreased"
                ),
                years=[analysis.source_year, analysis.target_year],
            )
            for metric in table.available_metrics[:MAX_BLOCK_ITEMS]
        ]
        if direction_items:
            blocks.append(
                AskBriefBlock(
                    kind=AskBriefBlockKind.INCREASES_DECREASES,
                    title="Increases and decreases by metric",
                    items=direction_items,
                    reference=AskBriefReference(
                        analysis_kind=analysis.kind, table_item_id=table.table_item_id
                    ),
                )
            )
        blocks.append(
            self._evidence_block(
                authority,
                table.citation_ids[:MAX_EVIDENCE_REFERENCES],
                "Source and target evidence",
            )
        )
        coverage = table.coverage
        return AskAnswerBrief(
            shape=AskBriefShape.PAIRWISE_COMPARISON,
            headline=f"Compared {analysis.source_year} → {analysis.target_year}",
            direct_answer=_clip(table.deterministic_summary, DIRECT_ANSWER_CHARS),
            key_findings=findings[:6],
            blocks=blocks[:6],
            analysis_kind=analysis.kind,
            evidence_ids=self._evidence_ids(authority, table.citation_ids),
            coverage=AskBriefCoverage(
                editions_in_scope=[analysis.source_year, analysis.target_year],
                editions_represented=[analysis.source_year, analysis.target_year],
                complete=coverage.unavailable_cells == 0 and not coverage.truncated,
                bounded=coverage.truncated or authority.bounded,
                counts={
                    "total_rows": coverage.total_rows,
                    "matched_rows": coverage.matched_rows,
                    "returned_rows": coverage.returned_rows,
                    "omitted_rows": coverage.omitted_rows,
                    "authoritative_cells": coverage.authoritative_cells,
                    "unavailable_cells": coverage.unavailable_cells,
                },
                summary=(
                    f"{coverage.total_rows} rows in scope · {coverage.matched_rows} matched · "
                    f"{coverage.returned_rows} shown · {coverage.unavailable_cells} cells without "
                    "an authoritative comparison"
                ),
            ),
            limitations=self._limitations(authority),
        )

    def _pairwise_findings(self, plan: AskPlan, authority: AuthorityResult) -> AskAnswerBrief:
        counts: dict[str, int] = {}
        for fact in authority.facts:
            change = fact.fact_type.rsplit("_", 1)[-1]
            counts[change] = counts.get(change, 0) + 1
        years = list(plan.resolved_editions) or self._represented_years(authority)
        span = f"Between {years[0]} and {years[-1]}, " if len(years) >= 2 else ""
        ordered_kinds = ["ADDED", "REMOVED", "MODIFIED"] + sorted(
            kind for kind in counts if kind not in {"ADDED", "REMOVED", "MODIFIED"}
        )
        parts = [f"{counts[key]} {key.lower()}" for key in ordered_kinds if counts.get(key)]
        direct = f"{span}CorpusDelta found {len(authority.facts)} validated findings" + (
            f": {', '.join(parts)}." if parts else "."
        )
        findings = [
            AskBriefFinding(
                finding_id=f"fact:{fact.fact_id}",
                statement=_clip(fact.statement, STATEMENT_CHARS),
                salience=self._fact_salience(fact),
                citation_ids=list(fact.citation_ids[:10]),
                fact_ids=[fact.fact_id],
            )
            for fact in authority.facts[:MAX_KEY_FINDINGS]
        ]
        ordered = sorted(
            authority.facts,
            key=lambda fact: {"ADDED": 0, "REMOVED": 1, "MODIFIED": 2}.get(
                fact.fact_type.rsplit("_", 1)[-1], 3
            ),
        )
        blocks = [
            AskBriefBlock(
                kind=AskBriefBlockKind.ADDED_REMOVED_MODIFIED,
                title="Added, removed, and modified findings",
                items=[
                    AskBriefBlockItem(
                        label=_clip(fact.fact_type.replace("_", " ").lower(), 200),
                        detail=_clip(fact.statement, 600),
                        years=years[:20],
                        salience=self._fact_salience(fact),
                        citation_ids=list(fact.citation_ids[:10]),
                        fact_ids=[fact.fact_id],
                    )
                    for fact in ordered[:MAX_BLOCK_ITEMS]
                ],
                note=(
                    f"{MAX_BLOCK_ITEMS} of {len(ordered)} findings shown"
                    if len(ordered) > MAX_BLOCK_ITEMS
                    else None
                ),
                reference=AskBriefReference(fact_ids=[fact.fact_id for fact in ordered[:25]]),
            ),
            self._evidence_block(
                authority,
                [item.citation_id for item in authority.citations[:MAX_EVIDENCE_REFERENCES]],
                "Source and target evidence",
            ),
        ]
        return AskAnswerBrief(
            shape=AskBriefShape.PAIRWISE_COMPARISON,
            headline=(
                f"Compared {years[0]} → {years[-1]}" if len(years) >= 2 else "Edition comparison"
            ),
            direct_answer=_clip(direct, DIRECT_ANSWER_CHARS),
            key_findings=findings,
            blocks=blocks,
            evidence_ids=self._evidence_ids(authority),
            coverage=AskBriefCoverage(
                editions_in_scope=years[:20],
                editions_represented=self._represented_years(authority)[:20],
                complete=None,
                bounded=authority.bounded,
                counts={key.lower(): value for key, value in counts.items() if value},
                summary=(
                    f"{len(authority.facts)} validated findings returned"
                    + (" (bounded to the highest-ranked findings)" if authority.bounded else "")
                ),
            ),
            limitations=self._limitations(authority),
        )

    @staticmethod
    def _fact_salience(fact: AskDeterministicFact) -> list[AskSalienceLabel]:
        change = fact.fact_type.rsplit("_", 1)[-1]
        if change == "ADDED":
            return [AskSalienceLabel.ADDED]
        if change == "REMOVED":
            return [AskSalienceLabel.REMOVED]
        if change in {"MODIFIED", "CHANGE", "EDITIONS"} or "NUMERIC" in fact.fact_type:
            return [AskSalienceLabel.NOTABLE_CHANGE]
        return []

    # -- evolution ----------------------------------------------------------------------

    def _evolution(self, plan: AskPlan, authority: AuthorityResult) -> AskAnswerBrief:
        lineages = [fact for fact in authority.facts if fact.fact_type == "TEMPORAL_LINEAGE"]
        events = [fact for fact in authority.facts if fact.fact_type.startswith("LINEAGE_EVENT_")]
        event_kind = {
            fact.fact_id: fact.fact_type.removeprefix("LINEAGE_EVENT_") for fact in events
        }
        counts: dict[str, int] = {}
        for fact in events:
            counts[event_kind[fact.fact_id]] = counts.get(event_kind[fact.fact_id], 0) + 1
        years = list(plan.resolved_editions) or self._represented_years(authority)
        span = f"({years[0]}–{years[-1]})" if len(years) >= 2 else ""
        summary_parts = [
            f"{counts[key]} {key.lower().replace('_', ' ')}"
            for key in (
                "CONTINUED",
                "MODIFIED_ACROSS_EDITIONS",
                "ADDED",
                "REMOVED",
                "LINEAGE_BREAK",
            )
            if counts.get(key)
        ]
        direct = (
            f"Across {len(years)} editions {span}, CorpusDelta traced {len(lineages)} validated "
            "structural lineages" + (f": {', '.join(summary_parts)}." if summary_parts else ".")
        )
        transitions = sorted(
            (fact for fact in events if event_kind[fact.fact_id] != "CONTINUED"),
            key=lambda fact: (int(fact.value or 0), fact.fact_id),
        )
        findings = [
            AskBriefFinding(
                finding_id=f"event:{fact.fact_id}",
                statement=_clip(fact.statement, STATEMENT_CHARS),
                salience=self._event_salience(event_kind[fact.fact_id]),
                citation_ids=list(fact.citation_ids[:10]),
                fact_ids=[fact.fact_id],
            )
            for fact in transitions[:MAX_KEY_FINDINGS]
        ]
        if not findings:
            findings = [
                AskBriefFinding(
                    finding_id=f"lineage:{fact.fact_id}",
                    statement=_clip(fact.statement, STATEMENT_CHARS),
                    citation_ids=list(fact.citation_ids[:10]),
                    fact_ids=[fact.fact_id],
                )
                for fact in lineages[:MAX_KEY_FINDINGS]
            ]
        timeline_items = []
        for year in years[:MAX_BLOCK_ITEMS]:
            year_counts: dict[str, int] = {}
            for fact in events:
                if fact.value == str(year):
                    kind = event_kind[fact.fact_id]
                    year_counts[kind] = year_counts.get(kind, 0) + 1
            detail = (
                " · ".join(
                    f"{count} {kind.lower().replace('_', ' ')}"
                    for kind, count in sorted(year_counts.items())
                )
                or "no lineage event recorded"
            )
            timeline_items.append(AskBriefBlockItem(label=str(year), detail=detail, years=[year]))
        blocks = [
            AskBriefBlock(
                kind=AskBriefBlockKind.EDITION_TIMELINE,
                title="Edition timeline",
                items=timeline_items,
            ),
        ]
        if transitions:
            blocks.append(
                AskBriefBlock(
                    kind=AskBriefBlockKind.TRANSITIONS,
                    title="Notable validated transitions",
                    items=[
                        AskBriefBlockItem(
                            label=_clip(fact.statement, 200),
                            years=[int(fact.value)] if fact.value else [],
                            salience=self._event_salience(event_kind[fact.fact_id]),
                            citation_ids=list(fact.citation_ids[:10]),
                            fact_ids=[fact.fact_id],
                        )
                        for fact in transitions[:MAX_BLOCK_ITEMS]
                    ],
                    note=(
                        f"{MAX_BLOCK_ITEMS} of {len(transitions)} transitions shown"
                        if len(transitions) > MAX_BLOCK_ITEMS
                        else None
                    ),
                )
            )
        if lineages:
            blocks.append(
                AskBriefBlock(
                    kind=AskBriefBlockKind.STRUCTURAL_EVOLUTION,
                    title="Validated structural lineages",
                    items=[
                        AskBriefBlockItem(
                            label=_clip(fact.statement, 200),
                            citation_ids=list(fact.citation_ids[:10]),
                            fact_ids=[fact.fact_id],
                        )
                        for fact in lineages[:MAX_BLOCK_ITEMS]
                    ],
                    note=(
                        f"{MAX_BLOCK_ITEMS} of {len(lineages)} lineages shown"
                        if len(lineages) > MAX_BLOCK_ITEMS
                        else None
                    ),
                    reference=AskBriefReference(
                        lineage_ids=[
                            fact.fact_id.removeprefix("lineage:") for fact in lineages[:25]
                        ]
                    ),
                )
            )
        boundaries = any("boundar" in item for item in authority.limitations)
        represented = self._represented_years(authority)
        return AskAnswerBrief(
            shape=AskBriefShape.MULTI_EDITION_EVOLUTION,
            headline="Evolution across editions",
            direct_answer=_clip(direct, DIRECT_ANSWER_CHARS),
            key_findings=findings,
            blocks=blocks[:6],
            evidence_ids=self._evidence_ids(authority),
            coverage=AskBriefCoverage(
                editions_in_scope=years[:20],
                editions_represented=represented[:20],
                missing_editions=[year for year in years if year not in represented][:20],
                complete=not boundaries,
                bounded=authority.bounded,
                counts={key.lower(): value for key, value in counts.items()},
                summary=(
                    f"{len(lineages)} lineages across {len(years)} editions"
                    + ("; explicit lineage boundaries present" if boundaries else "")
                ),
            ),
            limitations=self._limitations(authority),
        )

    @staticmethod
    def _event_salience(kind: str) -> list[AskSalienceLabel]:
        return {
            "ADDED": [AskSalienceLabel.ADDED],
            "REMOVED": [AskSalienceLabel.REMOVED],
            "MODIFIED_ACROSS_EDITIONS": [AskSalienceLabel.NOTABLE_CHANGE],
            "LINEAGE_BREAK": [AskSalienceLabel.EVIDENCE_GAP],
        }.get(kind, [])

    # -- numeric series ---------------------------------------------------------------

    def _numeric_series(
        self,
        plan: AskPlan,
        authority: AuthorityResult,
        analysis: AskMultiEditionNumericAnalysis,
        facts_by_id: dict[str, AskDeterministicFact],
    ) -> AskAnswerBrief:
        findings: list[AskBriefFinding] = []
        for segment in analysis.segments:
            persistent = (
                analysis.coverage.continuity_complete and analysis.coverage.segment_count == 1
            )
            salience = self._trend_salience(segment.trend, persistent)
            trend_fact = facts_by_id.get(f"trend:{segment.series_id}")
            statement = (
                trend_fact.statement
                if trend_fact
                else (
                    f"{segment.first_year}–{segment.last_year}: the authoritative trend is "
                    f"{segment.trend.lower()}."
                )
            )
            findings.append(
                AskBriefFinding(
                    finding_id=f"trend:{segment.series_id}",
                    statement=_clip(statement, STATEMENT_CHARS),
                    salience=salience,
                    citation_ids=list((trend_fact.citation_ids if trend_fact else [])[:10]),
                    fact_ids=[trend_fact.fact_id] if trend_fact else [],
                )
            )
            for point in (segment.points[0], segment.points[-1]):
                fact = facts_by_id.get(f"numeric:{segment.series_id}:{point.year}")
                if fact is None or any(item.fact_ids == [fact.fact_id] for item in findings):
                    continue
                findings.append(
                    AskBriefFinding(
                        finding_id=f"point:{fact.fact_id}",
                        statement=_clip(fact.statement, STATEMENT_CHARS),
                        citation_ids=list(fact.citation_ids[:10]),
                        fact_ids=[fact.fact_id],
                    )
                )
        findings = findings[:MAX_KEY_FINDINGS]
        if analysis.coverage.missing_editions and len(findings) < 6:
            findings.extend(
                self._gap_findings(
                    [
                        "No authoritative value exists for "
                        f"{_years_text(analysis.coverage.missing_editions)}."
                    ],
                    1,
                )
            )
        points = sorted(
            (
                (segment_index, point)
                for segment_index, segment in enumerate(analysis.segments, start=1)
                for point in segment.points
            ),
            key=lambda pair: (pair[1].year, pair[0]),
        )
        blocks = [
            AskBriefBlock(
                kind=AskBriefBlockKind.EDITION_VALUES,
                title="Exact values by edition",
                items=[
                    AskBriefBlockItem(
                        label=str(point.year),
                        detail=f"{point.numeric_kind.lower()} · segment {segment_index}",
                        value_display=_clip(point.value, 80),
                        years=[point.year],
                        citation_ids=list(point.citation_ids[:10]),
                        fact_ids=[
                            f"numeric:{analysis.segments[segment_index - 1].series_id}:{point.year}"
                        ],
                    )
                    for segment_index, point in points[:MAX_BLOCK_ITEMS]
                ],
                note=(
                    f"{MAX_BLOCK_ITEMS} of {len(points)} points shown"
                    if len(points) > MAX_BLOCK_ITEMS
                    else None
                ),
                reference=AskBriefReference(
                    analysis_kind=analysis.kind,
                    series_ids=[segment.series_id for segment in analysis.segments[:25]],
                ),
            )
        ]
        if analysis.boundaries:
            blocks.append(
                AskBriefBlock(
                    kind=AskBriefBlockKind.SERIES_CONTEXT,
                    title="Boundaries in the series",
                    items=[
                        AskBriefBlockItem(
                            label=f"{boundary.source_year} → {boundary.target_year}",
                            detail=_clip(
                                f"{boundary.break_type.lower()}: {boundary.reason.lower()}", 600
                            ),
                            years=[boundary.source_year, boundary.target_year],
                            salience=[AskSalienceLabel.EVIDENCE_GAP],
                        )
                        for boundary in analysis.boundaries[:MAX_BLOCK_ITEMS]
                    ],
                )
            )
        coverage = analysis.coverage
        return AskAnswerBrief(
            shape=AskBriefShape.NUMERIC_SERIES,
            headline="Across available editions",
            direct_answer=_clip(analysis.deterministic_summary, DIRECT_ANSWER_CHARS),
            key_findings=findings[:6],
            blocks=blocks[:6],
            analysis_kind=analysis.kind,
            evidence_ids=self._evidence_ids(authority, analysis.citation_ids),
            coverage=AskBriefCoverage(
                editions_in_scope=list(coverage.editions_in_scope)[:20],
                editions_represented=list(coverage.editions_represented)[:20],
                missing_editions=list(coverage.missing_editions)[:20],
                complete=coverage.continuity_complete,
                bounded=authority.bounded,
                counts={"segment_count": coverage.segment_count},
                summary=(
                    f"{len(coverage.editions_represented)} of {len(coverage.editions_in_scope)} "
                    f"editions represented in {coverage.segment_count} segment(s)"
                    + (
                        "; continuity complete"
                        if coverage.continuity_complete
                        else "; continuity incomplete"
                    )
                ),
            ),
            limitations=self._limitations(authority),
        )

    @staticmethod
    def _trend_salience(trend: str, persistent: bool) -> list[AskSalienceLabel]:
        if trend == "REVERSAL":
            return [AskSalienceLabel.REVERSAL]
        if trend == "INCREASING" and persistent:
            return [AskSalienceLabel.PERSISTENT_INCREASE]
        if trend == "DECREASING" and persistent:
            return [AskSalienceLabel.PERSISTENT_DECREASE]
        return []

    # -- pattern ------------------------------------------------------------------------

    def _pattern(
        self, plan: AskPlan, authority: AuthorityResult, analysis: AskMultiEditionPatternAnalysis
    ) -> AskAnswerBrief:
        verb = (
            _TREND_VERBS.get(str(analysis.matches[0].trend), "changed") if analysis.matches else ""
        )
        findings = [
            AskBriefFinding(
                finding_id=f"pattern:{match.segment.series_id}",
                statement=_clip(
                    f"{match.entity_label} · {match.metric_label} "
                    f"{_TREND_VERBS.get(str(match.trend), 'changed')} "
                    f"in every observed edition ({match.segment.first_year}–"
                    f"{match.segment.last_year}).",
                    STATEMENT_CHARS,
                ),
                salience=self._trend_salience(str(match.trend), True),
                citation_ids=list(match.citation_ids[:10]),
                fact_ids=[f"trend:{match.segment.series_id}"],
            )
            for match in analysis.matches[:MAX_KEY_FINDINGS]
        ]
        del verb
        coverage = analysis.coverage
        if coverage.excluded_discontinuous_or_incomplete and len(findings) < 6:
            findings.extend(
                self._gap_findings(
                    [
                        f"{coverage.excluded_discontinuous_or_incomplete} series were excluded "
                        "because deterministic continuity was unavailable across every "
                        "scoped edition."
                    ],
                    1,
                )
            )
        blocks = [
            AskBriefBlock(
                kind=AskBriefBlockKind.PATTERN_MATCHES,
                title="Matching identities",
                items=[
                    AskBriefBlockItem(
                        label=_clip(f"{match.entity_label} · {match.metric_label}", 200),
                        detail=_clip(
                            " · ".join(
                                f"{point.year}: {point.value}" for point in match.segment.points
                            ),
                            600,
                        ),
                        years=[point.year for point in match.segment.points][:20],
                        salience=self._trend_salience(str(match.trend), True),
                        citation_ids=list(match.citation_ids[:10]),
                    )
                    for match in analysis.matches[:MAX_BLOCK_ITEMS]
                ],
                note=(
                    f"{coverage.returned_identities} of {coverage.matched_identities} matching "
                    "series returned"
                    if coverage.omitted_identities or len(analysis.matches) > MAX_BLOCK_ITEMS
                    else None
                ),
                reference=AskBriefReference(
                    analysis_kind=analysis.kind,
                    series_ids=[match.segment.series_id for match in analysis.matches[:25]],
                ),
            )
        ]
        return AskAnswerBrief(
            shape=AskBriefShape.PATTERN_ANALYSIS,
            headline="Pattern across available editions",
            direct_answer=_clip(analysis.deterministic_summary, DIRECT_ANSWER_CHARS),
            key_findings=findings[:6],
            blocks=blocks,
            analysis_kind=analysis.kind,
            evidence_ids=self._evidence_ids(authority, analysis.citation_ids),
            coverage=AskBriefCoverage(
                editions_in_scope=list(coverage.editions_in_scope)[:20],
                editions_represented=list(coverage.editions_in_scope)[:20],
                complete=True,
                bounded=coverage.truncated or authority.bounded,
                counts={
                    "total_series": coverage.total_series,
                    "eligible_continuous_identities": coverage.eligible_continuous_identities,
                    "matched_identities": coverage.matched_identities,
                    "returned_identities": coverage.returned_identities,
                    "excluded_discontinuous_or_incomplete": (
                        coverage.excluded_discontinuous_or_incomplete
                    ),
                },
                summary=(
                    f"{coverage.matched_identities} of {coverage.eligible_continuous_identities} "
                    f"complete series matched; {coverage.returned_identities} returned"
                ),
            ),
            limitations=self._limitations(authority),
        )

    # -- ranking ------------------------------------------------------------------------

    def _ranking(
        self,
        plan: AskPlan,
        authority: AuthorityResult,
        analysis: AskMultiEditionChangeRankingAnalysis,
        facts_by_id: dict[str, AskDeterministicFact],
    ) -> AskAnswerBrief:
        intent = str(analysis.ranking_intent)
        top_label = _RANKING_SALIENCE[intent]
        title = _RANKING_TITLES[intent]
        # Presentation only: every value, year, and delta below is an authority field.
        direct = analysis.deterministic_summary.replace(intent, title)
        if analysis.matches:
            first = analysis.matches[0]
            direct = (
                f"Across {analysis.coverage.ranked_identities} complete series, "
                f"{first.entity_label} had the {title} in {first.metric_label}: "
                f"{first.first_value} → {first.latest_value} ({first.signed_delta_display}) "
                f"from {first.first_year} to {first.latest_year}."
            )
        findings = []
        for match in analysis.matches[:3]:
            fact = facts_by_id.get(f"ranking-change:{match.segment.series_id}")
            statement = (
                f"#{match.rank} {match.entity_label} · {match.metric_label}: "
                f"{match.first_value} → {match.latest_value} ({match.signed_delta_display}) "
                f"from {match.first_year} to {match.latest_year}."
            )
            findings.append(
                AskBriefFinding(
                    finding_id=f"rank:{match.rank}",
                    statement=_clip(statement, STATEMENT_CHARS),
                    salience=[top_label if match.rank == 1 else AskSalienceLabel.NOTABLE_CHANGE],
                    citation_ids=list(match.citation_ids[:10]),
                    fact_ids=[fact.fact_id] if fact else [],
                )
            )
        coverage = analysis.coverage
        blocks = [
            AskBriefBlock(
                kind=AskBriefBlockKind.RANKED_CHANGES,
                title=_clip(
                    f"Ranked by {_RANKING_TITLES[intent]} in {analysis.metric_label}, "
                    "first to latest",
                    80,
                ),
                items=[
                    AskBriefBlockItem(
                        label=_clip(f"#{match.rank} {match.entity_label}", 200),
                        detail=_clip(
                            f"{match.first_value} ({match.first_year}) → {match.latest_value} "
                            f"({match.latest_year}) · trend {str(match.trend).lower()}",
                            600,
                        ),
                        value_display=_clip(match.signed_delta_display, 80),
                        years=[match.first_year, match.latest_year],
                        salience=[
                            top_label if match.rank == 1 else AskSalienceLabel.NOTABLE_CHANGE
                        ],
                        citation_ids=list(match.citation_ids[:10]),
                    )
                    for match in analysis.matches[:MAX_BLOCK_ITEMS]
                ],
                note=(
                    f"{min(MAX_BLOCK_ITEMS, len(analysis.matches))} of "
                    f"{coverage.ranked_identities} "
                    "ranked series shown"
                    if coverage.ranked_identities > min(MAX_BLOCK_ITEMS, len(analysis.matches))
                    else None
                ),
                reference=AskBriefReference(
                    analysis_kind=analysis.kind,
                    match_ranks=[match.rank for match in analysis.matches[:25]],
                    series_ids=[match.segment.series_id for match in analysis.matches[:25]],
                ),
            )
        ]
        return AskAnswerBrief(
            shape=AskBriefShape.CHANGE_RANKING,
            headline=_clip(f"Ranked: {_RANKING_TITLES[intent]} in {analysis.metric_label}", 120),
            direct_answer=_clip(direct, DIRECT_ANSWER_CHARS),
            key_findings=findings,
            blocks=blocks,
            analysis_kind=analysis.kind,
            evidence_ids=self._evidence_ids(authority, analysis.citation_ids),
            coverage=AskBriefCoverage(
                editions_in_scope=list(coverage.editions_in_scope)[:20],
                editions_represented=list(coverage.editions_in_scope)[:20],
                complete=True,
                bounded=coverage.truncated or authority.bounded,
                counts={
                    "total_series": coverage.total_series,
                    "eligible_continuous_identities": coverage.eligible_continuous_identities,
                    "ranked_identities": coverage.ranked_identities,
                    "returned_identities": coverage.returned_identities,
                    "excluded_discontinuous_or_incomplete": (
                        coverage.excluded_discontinuous_or_incomplete
                    ),
                    "excluded_invalid_numeric": coverage.excluded_invalid_numeric,
                },
                summary=(
                    f"{coverage.ranked_identities} complete series ranked; "
                    f"{coverage.returned_identities} returned"
                ),
            ),
            limitations=self._limitations(authority),
        )

    # -- document and structured ------------------------------------------------------

    def _document(self, plan: AskPlan, authority: AuthorityResult) -> AskAnswerBrief:
        citations = authority.citations
        documents = _unique(item.document_title or "untitled document" for item in citations)
        years = self._represented_years(authority)
        strongest = citations[0]
        location = f"{strongest.document_title or 'document'}"
        if strongest.year is not None:
            location += f" ({strongest.year}"
            if strongest.page_numbers:
                location += f", p. {strongest.page_numbers[0]}"
            location += ")"
        direct = (
            f"{len(citations)} relevant passages were retrieved from {len(documents)} "
            f"document(s) ({_years_text(years)}). Strongest match, {location}: "
            f"“{_clip(strongest.excerpt, EXCERPT_CHARS)}”"
        )
        findings = [
            AskBriefFinding(
                finding_id=f"excerpt:{item.citation_id}",
                statement=_clip(item.excerpt, STATEMENT_CHARS),
                citation_ids=[item.citation_id],
            )
            for item in citations[:3]
        ]
        blocks = [
            AskBriefBlock(
                kind=AskBriefBlockKind.EXCERPTS,
                title="Strongest evidence excerpts",
                items=[
                    AskBriefBlockItem(
                        label=self._citation_label(item),
                        detail=_clip(item.excerpt, EXCERPT_CHARS),
                        years=[item.year] if item.year is not None else [],
                        citation_ids=[item.citation_id],
                    )
                    for item in citations[:MAX_BLOCK_ITEMS]
                ],
                note=(
                    f"{MAX_BLOCK_ITEMS} of {len(citations)} excerpts shown"
                    if len(citations) > MAX_BLOCK_ITEMS
                    else None
                ),
            ),
            self._context_block(citations),
        ]
        return AskAnswerBrief(
            shape=AskBriefShape.DOCUMENT_EVIDENCE,
            headline="Document evidence",
            direct_answer=_clip(direct, DIRECT_ANSWER_CHARS),
            key_findings=findings,
            blocks=blocks,
            evidence_ids=self._evidence_ids(authority),
            coverage=AskBriefCoverage(
                editions_in_scope=list(authority.scope.years)[:20],
                editions_represented=years[:20],
                missing_editions=[year for year in authority.scope.years if year not in years][:20],
                complete=None,
                bounded=authority.bounded,
                counts={"passages": len(citations), "documents": len(documents)},
                summary=(
                    f"{len(citations)} passages from {len(documents)} document(s); evidence "
                    "retrieval is bounded and does not establish absence"
                ),
            ),
            limitations=self._limitations(authority),
        )

    def _structured(self, plan: AskPlan, authority: AuthorityResult) -> AskAnswerBrief:
        rows = [item for item in authority.citations if item.authority_type == "STRUCTURED_TABLE"]
        others = [item for item in authority.citations if item.authority_type != "STRUCTURED_TABLE"]
        documents = _unique(item.document_title or "untitled document" for item in rows)
        years = sorted({item.year for item in rows if item.year is not None})
        first = rows[0] if rows else authority.citations[0]
        direct = (
            f"{len(rows)} matching table row(s) were found in {len(documents)} document(s) "
            f"({_years_text(years)}). First match ({first.document_title or 'document'}"
            f"{f', {first.year}' if first.year is not None else ''}): "
            f"{self._row_text(first)}"
        )
        findings = [
            AskBriefFinding(
                finding_id=f"row:{item.citation_id}",
                statement=self._row_text(item),
                citation_ids=[item.citation_id],
            )
            for item in rows[:3]
        ]
        blocks = [
            AskBriefBlock(
                kind=AskBriefBlockKind.TABLE_ROWS,
                title="Matching table rows",
                items=[
                    AskBriefBlockItem(
                        label=self._citation_label(item),
                        detail=self._row_text(item),
                        years=[item.year] if item.year is not None else [],
                        citation_ids=[item.citation_id],
                    )
                    for item in rows[:MAX_BLOCK_ITEMS]
                ],
                note=(
                    f"{MAX_BLOCK_ITEMS} of {len(rows)} rows shown"
                    if len(rows) > MAX_BLOCK_ITEMS
                    else None
                ),
            ),
            self._context_block(rows or authority.citations),
        ]
        if others:
            blocks.append(
                AskBriefBlock(
                    kind=AskBriefBlockKind.EXCERPTS,
                    title="Related excerpts",
                    items=[
                        AskBriefBlockItem(
                            label=self._citation_label(item),
                            detail=_clip(item.excerpt, EXCERPT_CHARS),
                            years=[item.year] if item.year is not None else [],
                            citation_ids=[item.citation_id],
                        )
                        for item in others[:MAX_BLOCK_ITEMS]
                    ],
                )
            )
        return AskAnswerBrief(
            shape=AskBriefShape.STRUCTURED_TABLE,
            headline="Structured table evidence",
            direct_answer=_clip(direct, DIRECT_ANSWER_CHARS),
            key_findings=findings,
            blocks=blocks,
            evidence_ids=self._evidence_ids(authority),
            coverage=AskBriefCoverage(
                editions_in_scope=list(authority.scope.years)[:20],
                editions_represented=years[:20],
                missing_editions=[year for year in authority.scope.years if year not in years][:20],
                complete=None,
                bounded=authority.bounded,
                counts={"rows": len(rows), "documents": len(documents)},
                summary=(
                    f"{len(rows)} matching rows from {len(documents)} document(s)"
                    + ("; bounded to the highest-ranked rows" if authority.bounded else "")
                ),
            ),
            limitations=self._limitations(authority),
        )

    @staticmethod
    def _row_text(citation: AskCitation) -> str:
        data = citation.structured_data or {}
        pairs = [f"{key}: {value}" for key, value in data.items() if value not in (None, "")]
        text = "; ".join(pairs) if pairs else citation.excerpt
        return _clip(text, STATEMENT_CHARS)

    def _context_block(self, citations: Sequence[AskCitation]) -> AskBriefBlock:
        items = []
        seen: set[str] = set()
        for citation in citations:
            key = str(citation.document_id)
            if key in seen:
                continue
            seen.add(key)
            sections = _unique(
                item.section_title or ""
                for item in citations
                if str(item.document_id) == key and item.section_title
            )
            pages = sorted(
                {
                    page
                    for item in citations
                    if str(item.document_id) == key
                    for page in item.page_numbers
                }
            )
            detail_parts = []
            if sections:
                detail_parts.append("sections: " + "; ".join(sections[:4]))
            if pages:
                detail_parts.append("pages: " + ", ".join(str(page) for page in pages[:12]))
            items.append(
                AskBriefBlockItem(
                    label=_clip(
                        f"{citation.document_title or 'untitled document'}"
                        + (f" · {citation.year}" if citation.year is not None else ""),
                        200,
                    ),
                    detail=_clip(" · ".join(detail_parts), 600) if detail_parts else None,
                    years=[citation.year] if citation.year is not None else [],
                    citation_ids=[
                        item.citation_id for item in citations if str(item.document_id) == key
                    ][:10],
                )
            )
            if len(items) >= MAX_BLOCK_ITEMS:
                break
        return AskBriefBlock(
            kind=AskBriefBlockKind.DOCUMENT_CONTEXT, title="Document context", items=items
        )
