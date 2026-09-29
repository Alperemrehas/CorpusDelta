import re
import uuid
from dataclasses import dataclass, field

import pytest

from corpusdelta.schemas.ask import (
    AskAnalysisCoverage,
    AskCitation,
    AskDeterministicFact,
    AskKeyChange,
    AskMultiEditionChangeRankingAnalysis,
    AskMultiEditionNumericAnalysis,
    AskMultiEditionPatternAnalysis,
    AskNumericTableAnalysis,
    AskResolvedScope,
    AskScopeMode,
    AskTableProjection,
    AskTemporalBoundary,
    AskTemporalCoverage,
    AskTemporalNumericPoint,
    AskTemporalNumericSegment,
    AskTemporalPatternCoverage,
    AskTemporalPatternMatch,
    AskTemporalRankingCoverage,
    AskTemporalRankingMatch,
)
from corpusdelta.schemas.ask_answer import AskBriefBlockKind, AskBriefShape, AskSalienceLabel
from corpusdelta.schemas.ask_plan import (
    AskAuthorityKind,
    AskIntent,
    AskPlan,
    AskPlanReason,
    AskPlanStatus,
    AskTemporalScopeKind,
)
from corpusdelta.services.ask_answer_composer import (
    MAX_BLOCK_ITEMS,
    MAX_KEY_FINDINGS,
    AskAnswerComposer,
)

FORBIDDEN = re.compile(
    r"\b(?:because|due to|caused|led to|driven by|as a result|impact|strategic|significant|"
    r"important|suggests|indicates|improved|worsened|better|worse)\b",
    re.IGNORECASE,
)


def uid(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"corpusdelta-composer:{name}")


@dataclass
class Authority:
    scope: AskResolvedScope
    citations: list[AskCitation] = field(default_factory=list)
    facts: list[AskDeterministicFact] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    analysis: object = None
    bounded: bool = False


def scope(years: list[int] | None = None) -> AskResolvedScope:
    years = years or [2024, 2025, 2026]
    return AskResolvedScope(
        mode=AskScopeMode.FAMILY,
        family_key="annual_reports",
        document_ids=[uid(f"document:{year}") for year in years],
        years=years,
    )


def plan(intent: AskIntent, authority: AskAuthorityKind, years: list[int]) -> AskPlan:
    return AskPlan(
        intent=intent,
        intent_label="label",
        authority=authority,
        authority_label="label",
        temporal_scope=AskTemporalScopeKind.MULTI_EDITION,
        temporal_scope_label="label",
        resolved_editions=years,
        document_ids=[uid(f"document:{year}") for year in years],
        status=AskPlanStatus.READY,
    )


def citation(
    citation_id: str,
    *,
    year: int = 2026,
    excerpt: str = "The report records the supported statement.",
    authority_type: str = "SEMANTIC_CHUNK",
    side: str | None = None,
    structured_data: dict[str, object] | None = None,
    lineage_id: str | None = None,
) -> AskCitation:
    data = dict(structured_data or {})
    if side:
        data["side"] = side
    return AskCitation(
        citation_id=citation_id,
        authority_type=authority_type,
        document_id=uid(f"document:{year}"),
        document_title="Generic report",
        year=year,
        page_numbers=[4],
        excerpt=excerpt,
        section_title="Section A",
        lineage_id=lineage_id,
        structured_data=data or None,
    )


def point(year: int, value: str, series_id: str = "series:a") -> AskTemporalNumericPoint:
    return AskTemporalNumericPoint(
        document_id=uid(f"document:{year}"),
        year=year,
        table_id=uid(f"table:{year}"),
        value=value,
        raw_value=value,
        numeric_kind="NUMBER",
        comparison_id=uid(f"comparison:{year}"),
        comparison_item_id=uid(f"item:{series_id}:{year}"),
        citation_ids=[f"m5:{series_id}:{year}"],
    )


def segment(
    values: tuple[str, ...], trend: str, series_id: str = "series:a"
) -> AskTemporalNumericSegment:
    years = (2024, 2025, 2026)[: len(values)]
    return AskTemporalNumericSegment(
        series_id=series_id,
        normalized_row_key="entity a",
        normalized_column="metric a",
        first_year=years[0],
        last_year=years[-1],
        trend=trend,
        numeric_kind="NUMBER",
        points=[point(year, value, series_id) for year, value in zip(years, values, strict=True)],
    )


def temporal_coverage(complete: bool = True) -> AskTemporalCoverage:
    return AskTemporalCoverage(
        editions_in_scope=[2024, 2025, 2026],
        editions_represented=[2024, 2025, 2026] if complete else [2024, 2025],
        missing_editions=[] if complete else [2026],
        segment_count=1,
        continuity_complete=complete,
    )


def all_strings(brief) -> list[str]:  # type: ignore[no-untyped-def]
    return brief.text_pool()


# -- pairwise table --------------------------------------------------------------------------


def table_analysis() -> tuple[
    AskNumericTableAnalysis, list[AskDeterministicFact], list[AskCitation]
]:
    table_id = uid("table-item")
    citations = [
        citation("m4:source", year=2025, side="SOURCE", authority_type="M4_ANALYTICAL_EVIDENCE"),
        citation("m4:target", year=2026, side="TARGET", authority_type="M4_ANALYTICAL_EVIDENCE"),
    ]
    changes = [
        AskKeyChange(
            fact_id=f"cell:{key}:{metric}",
            metric=metric,
            normalized_row_key=key,
            display_label=key.title(),
            source_value=source,
            target_value=target,
            absolute_delta=delta,
            absolute_delta_display=f"{delta}",
            relative_percentage_change_display=None,
            percentage_point_delta_display=None,
            direction="INCREASED" if not delta.startswith("-") else "DECREASED",
            comparison_item_id=uid(f"item:{key}:{metric}"),
        )
        for key, metric, source, target, delta in (
            ("north", "Metric A", "10", "14", "+4"),
            ("south", "Metric A", "10", "11", "+1"),
            ("north", "Metric B", "9", "6", "-3"),
        )
    ]
    facts = [
        AskDeterministicFact(
            fact_id=change.fact_id,
            fact_type="PAIRWISE_NUMERIC_CHANGE",
            statement=(
                f"{change.display_label} {change.metric} changed from {change.source_value} to "
                f"{change.target_value} ({change.absolute_delta_display})."
            ),
            citation_ids=["m4:source", "m4:target"],
        )
        for change in changes
    ]
    table = AskTableProjection(
        table_item_id=table_id,
        source_table_id=uid("source-table"),
        target_table_id=uid("target-table"),
        dimension_labels=["Region"],
        requested_metrics=["Metric A", "Metric B"],
        available_metrics=["Metric A", "Metric B"],
        unavailable_metrics=["Metric C"],
        citation_ids=["m4:source", "m4:target"],
        deterministic_summary="Two regions were compared across two metrics.",
        coverage=AskAnalysisCoverage(
            total_rows=2,
            matched_rows=2,
            returned_rows=2,
            omitted_rows=0,
            truncated=False,
            authoritative_cells=4,
            unavailable_cells=1,
            increase_counts={"Metric A": 2, "Metric B": 0},
            decrease_counts={"Metric A": 0, "Metric B": 1},
        ),
        rows=[],
        key_changes=changes,
    )
    analysis = AskNumericTableAnalysis(
        comparison_id=uid("comparison"),
        source_document_id=uid("document:2025"),
        target_document_id=uid("document:2026"),
        source_year=2025,
        target_year=2026,
        selected_table_item_id=table_id,
        deterministic_summary=table.deterministic_summary,
        tables=[table],
    )
    return analysis, facts, citations


def test_pairwise_table_brief_is_shaped_and_salience_comes_from_key_changes() -> None:
    analysis, facts, citations = table_analysis()
    authority = Authority(scope([2025, 2026]), citations, facts, [], analysis)
    brief = AskAnswerComposer().compose(
        plan(AskIntent.PAIRWISE_CHANGE, AskAuthorityKind.PAIRWISE_COMPARISON, [2025, 2026]),
        authority,
    )

    assert brief.shape == AskBriefShape.PAIRWISE_COMPARISON
    assert brief.headline == "Compared 2025 → 2026"
    assert brief.direct_answer == analysis.deterministic_summary
    assert [finding.salience for finding in brief.key_findings[:3]] == [
        [AskSalienceLabel.LARGEST_INCREASE],
        [AskSalienceLabel.NOTABLE_CHANGE],
        [AskSalienceLabel.LARGEST_DECREASE],
    ]
    assert brief.key_findings[0].statement == facts[0].statement
    assert brief.key_findings[0].fact_ids == [facts[0].fact_id]
    assert brief.key_findings[-1].salience == [AskSalienceLabel.EVIDENCE_GAP]
    assert "Metric C" in brief.key_findings[-1].statement
    kinds = [block.kind for block in brief.blocks]
    assert kinds == [
        AskBriefBlockKind.KEY_CHANGES,
        AskBriefBlockKind.INCREASES_DECREASES,
        AskBriefBlockKind.SOURCE_TARGET_EVIDENCE,
    ]
    assert brief.blocks[0].items[0].value_display == "+4"
    assert brief.blocks[1].items[0].detail == "2 rows increased · 0 rows decreased"
    evidence_labels = [item.label for item in brief.blocks[2].items]
    assert "SOURCE" in evidence_labels[0] and "TARGET" in evidence_labels[1]
    assert brief.coverage.complete is False
    assert brief.coverage.counts["unavailable_cells"] == 1
    assert brief.evidence_ids == ["m4:source", "m4:target"]


def test_pairwise_fallback_findings_use_existing_statements_and_change_kinds() -> None:
    citations = [citation("m4:one", year=2025, side="SOURCE", authority_type="M4_EVIDENCE")]
    facts = [
        AskDeterministicFact(
            fact_id="m4:a",
            fact_type="SECTION_ADDED",
            statement="2025 to 2026: section finding is added.",
            citation_ids=["m4:one"],
        ),
        AskDeterministicFact(
            fact_id="m4:b",
            fact_type="TABLE_REMOVED",
            statement="2025 to 2026: table finding is removed.",
            citation_ids=["m4:one"],
        ),
        AskDeterministicFact(
            fact_id="m4:c",
            fact_type="SECTION_MODIFIED",
            statement="2025 to 2026: section finding is modified.",
            citation_ids=["m4:one"],
        ),
    ]
    authority = Authority(scope([2025, 2026]), citations, facts, [], None, bounded=True)
    brief = AskAnswerComposer().compose(
        plan(AskIntent.PAIRWISE_CHANGE, AskAuthorityKind.PAIRWISE_COMPARISON, [2025, 2026]),
        authority,
    )

    assert brief.direct_answer.startswith("Between 2025 and 2026, CorpusDelta found 3 validated")
    assert "1 added, 1 removed, 1 modified" in brief.direct_answer
    assert [finding.salience for finding in brief.key_findings] == [
        [AskSalienceLabel.ADDED],
        [AskSalienceLabel.REMOVED],
        [AskSalienceLabel.NOTABLE_CHANGE],
    ]
    assert brief.blocks[0].kind == AskBriefBlockKind.ADDED_REMOVED_MODIFIED
    assert brief.coverage.bounded is True


# -- evolution -----------------------------------------------------------------------------


def test_evolution_brief_builds_timeline_from_lineage_event_facts() -> None:
    citations = [
        citation(f"m4:{year}", year=year, lineage_id="lineage-1") for year in (2024, 2025, 2026)
    ]
    facts = [
        AskDeterministicFact(
            fact_id="lineage:lineage-1",
            fact_type="TEMPORAL_LINEAGE",
            statement=(
                "Lineage years 2024 → 2025 → 2026; events 2025 CONTINUED → "
                "2026 MODIFIED_ACROSS_EDITIONS."
            ),
            citation_ids=["m4:2024", "m4:2025", "m4:2026"],
        ),
        AskDeterministicFact(
            fact_id="lineage:lineage-1:2025:CONTINUED",
            fact_type="LINEAGE_EVENT_CONTINUED",
            statement="2025: section lineage continued.",
            value="2025",
            citation_ids=["m4:2025"],
        ),
        AskDeterministicFact(
            fact_id="lineage:lineage-1:2026:MODIFIED_ACROSS_EDITIONS",
            fact_type="LINEAGE_EVENT_MODIFIED_ACROSS_EDITIONS",
            statement="2026: section lineage modified across editions.",
            value="2026",
            citation_ids=["m4:2026"],
        ),
    ]
    authority = Authority(
        scope(),
        citations,
        facts,
        [
            (
                "The temporal plan contains 1 explicit lineage boundaries; no continuity is "
                "inferred across them."
            )
        ],
        None,
    )
    brief = AskAnswerComposer().compose(
        plan(
            AskIntent.MULTI_EDITION_EVOLUTION,
            AskAuthorityKind.MULTI_EDITION_EVOLUTION,
            [2024, 2025, 2026],
        ),
        authority,
    )

    assert brief.shape == AskBriefShape.MULTI_EDITION_EVOLUTION
    assert brief.direct_answer.startswith(
        "Across 3 editions (2024–2026), CorpusDelta traced 1 validated"
    )
    assert brief.key_findings[0].salience == [AskSalienceLabel.NOTABLE_CHANGE]
    assert brief.key_findings[0].fact_ids == ["lineage:lineage-1:2026:MODIFIED_ACROSS_EDITIONS"]
    timeline = brief.blocks[0]
    assert timeline.kind == AskBriefBlockKind.EDITION_TIMELINE
    assert [item.label for item in timeline.items] == ["2024", "2025", "2026"]
    assert timeline.items[2].detail == "1 modified across editions"
    assert [block.kind for block in brief.blocks[1:]] == [
        AskBriefBlockKind.TRANSITIONS,
        AskBriefBlockKind.STRUCTURAL_EVOLUTION,
    ]
    assert brief.coverage.complete is False


# -- numeric series ------------------------------------------------------------------------


def numeric_analysis(values: tuple[str, ...], trend: str, complete: bool = True):  # type: ignore[no-untyped-def]
    return AskMultiEditionNumericAnalysis(
        family_key="annual_reports",
        entity_label="entity a",
        metric_label="metric a",
        temporal_plan_version=1,
        temporal_plan_fingerprint="a" * 64,
        temporal_lineage_version=1,
        temporal_lineage_fingerprint="b" * 64,
        deterministic_summary=(
            "Entity a metric a has one authoritative segment across the editions."
        ),
        citation_ids=[f"m5:series:a:{year}" for year in (2024, 2025, 2026)[: len(values)]],
        coverage=temporal_coverage(complete),
        segments=[segment(values, trend)],
        boundaries=(
            []
            if complete
            else [
                AskTemporalBoundary(
                    break_type="LINEAGE_BREAK", source_year=2025, target_year=2026, reason="MISSING"
                )
            ]
        ),
    )


def numeric_facts(values: tuple[str, ...]) -> list[AskDeterministicFact]:
    years = (2024, 2025, 2026)[: len(values)]
    facts = [
        AskDeterministicFact(
            fact_id=f"numeric:series:a:{year}",
            fact_type="NUMERIC_POINT",
            statement=f"In {year}, entity a metric a was {value}.",
            value=value,
            citation_ids=[f"m5:series:a:{year}"],
        )
        for year, value in zip(years, values, strict=True)
    ]
    facts.append(
        AskDeterministicFact(
            fact_id="trend:series:a",
            fact_type="NUMERIC_TREND",
            statement="The authoritative trend for entity a metric a is INCREASING.",
            citation_ids=[f"m5:series:a:{year}" for year in years],
        )
    )
    return facts


def test_numeric_series_brief_uses_exact_values_and_persistent_salience() -> None:
    values = ("10", "15", "20")
    analysis = numeric_analysis(values, "INCREASING")
    citations = [citation(f"m5:series:a:{year}", year=year) for year in (2024, 2025, 2026)]
    authority = Authority(scope(), citations, numeric_facts(values), [], analysis)
    brief = AskAnswerComposer().compose(
        plan(AskIntent.NUMERIC_SERIES, AskAuthorityKind.NUMERIC_SERIES, [2024, 2025, 2026]),
        authority,
    )

    assert brief.shape == AskBriefShape.NUMERIC_SERIES
    assert brief.direct_answer == analysis.deterministic_summary
    assert brief.key_findings[0].salience == [AskSalienceLabel.PERSISTENT_INCREASE]
    assert (
        brief.key_findings[0].statement
        == "The authoritative trend for entity a metric a is INCREASING."
    )
    assert [finding.fact_ids for finding in brief.key_findings[1:3]] == [
        ["numeric:series:a:2024"],
        ["numeric:series:a:2026"],
    ]
    block = brief.blocks[0]
    assert block.kind == AskBriefBlockKind.EDITION_VALUES
    assert [item.value_display for item in block.items] == ["10", "15", "20"]
    assert brief.coverage.complete is True
    assert brief.coverage.missing_editions == []


def test_numeric_series_reversal_and_gaps_are_honest() -> None:
    values = ("10", "15")
    analysis = numeric_analysis(values, "REVERSAL", complete=False)
    citations = [citation(f"m5:series:a:{year}", year=year) for year in (2024, 2025)]
    authority = Authority(scope(), citations, numeric_facts(values), [], analysis)
    brief = AskAnswerComposer().compose(
        plan(AskIntent.NUMERIC_SERIES, AskAuthorityKind.NUMERIC_SERIES, [2024, 2025, 2026]),
        authority,
    )

    assert brief.key_findings[0].salience == [AskSalienceLabel.REVERSAL]
    assert any(
        finding.salience == [AskSalienceLabel.EVIDENCE_GAP] and "2026" in finding.statement
        for finding in brief.key_findings
    )
    assert brief.blocks[1].kind == AskBriefBlockKind.SERIES_CONTEXT
    assert brief.coverage.complete is False
    assert brief.coverage.missing_editions == [2026]


def test_indeterminate_or_split_trends_get_no_persistent_salience() -> None:
    analysis = numeric_analysis(("10", "15", "20"), "INCREASING", complete=False)
    citations = [citation(f"m5:series:a:{year}", year=year) for year in (2024, 2025, 2026)]
    authority = Authority(scope(), citations, [], [], analysis)
    brief = AskAnswerComposer().compose(
        plan(AskIntent.NUMERIC_SERIES, AskAuthorityKind.NUMERIC_SERIES, [2024, 2025, 2026]),
        authority,
    )
    assert brief.key_findings[0].salience == []


# -- pattern and ranking ---------------------------------------------------------------------


def test_pattern_brief_lists_matches_without_causal_language() -> None:
    match = AskTemporalPatternMatch(
        entity_label="entity a",
        metric_label="metric a",
        trend="INCREASING",
        coverage=temporal_coverage(),
        segment=segment(("10", "15", "20"), "INCREASING"),
        citation_ids=["m5:series:a:2024"],
    )
    analysis = AskMultiEditionPatternAnalysis(
        family_key="annual_reports",
        requested_pattern="CONSISTENTLY_INCREASING",
        metric_label=None,
        temporal_plan_version=1,
        temporal_plan_fingerprint="a" * 64,
        temporal_lineage_version=1,
        temporal_lineage_fingerprint="b" * 64,
        deterministic_summary=(
            "CorpusDelta found 1 complete series that increased in every observed edition."
        ),
        citation_ids=["m5:series:a:2024"],
        coverage=AskTemporalPatternCoverage(
            editions_in_scope=[2024, 2025, 2026],
            total_series=3,
            grouped_identities=3,
            eligible_continuous_identities=2,
            matched_identities=1,
            returned_identities=1,
            omitted_identities=0,
            truncated=False,
            excluded_discontinuous_or_incomplete=1,
        ),
        matches=[match],
        limitations=["1 identities were excluded because their series is incomplete."],
    )
    authority = Authority(scope(), [citation("m5:series:a:2024", year=2024)], [], [], analysis)
    brief = AskAnswerComposer().compose(
        plan(AskIntent.TEMPORAL_PATTERN, AskAuthorityKind.PATTERN_ANALYSIS, [2024, 2025, 2026]),
        authority,
    )

    assert brief.shape == AskBriefShape.PATTERN_ANALYSIS
    assert brief.key_findings[0].statement == (
        "entity a · metric a increased in every observed edition (2024–2026)."
    )
    assert brief.key_findings[0].salience == [AskSalienceLabel.PERSISTENT_INCREASE]
    assert brief.key_findings[1].salience == [AskSalienceLabel.EVIDENCE_GAP]
    assert brief.blocks[0].kind == AskBriefBlockKind.PATTERN_MATCHES
    assert brief.blocks[0].items[0].detail == "2024: 10 · 2025: 15 · 2026: 20"
    assert brief.limitations == analysis.limitations


def ranking_analysis(count: int) -> AskMultiEditionChangeRankingAnalysis:
    matches = [
        AskTemporalRankingMatch(
            rank=rank,
            entity_label=f"entity {rank}",
            metric_label="metric a",
            first_year=2024,
            latest_year=2026,
            first_value="10",
            latest_value=str(10 + (count - rank + 1) * 2),
            signed_delta=str((count - rank + 1) * 2),
            signed_delta_display=f"+{(count - rank + 1) * 2}",
            absolute_delta=str((count - rank + 1) * 2),
            absolute_delta_display=str((count - rank + 1) * 2),
            numeric_kind="NUMBER",
            trend="INCREASING",
            coverage=temporal_coverage(),
            segment=segment(
                ("10", "12", str(10 + (count - rank + 1) * 2)), "INCREASING", f"series:{rank}"
            ),
            citation_ids=[f"m5:series:{rank}:2026"],
        )
        for rank in range(1, count + 1)
    ]
    return AskMultiEditionChangeRankingAnalysis(
        family_key="annual_reports",
        ranking_intent="LARGEST_INCREASE",
        metric_label="metric a",
        temporal_plan_version=1,
        temporal_plan_fingerprint="a" * 64,
        temporal_lineage_version=1,
        temporal_lineage_fingerprint="b" * 64,
        deterministic_summary=(
            f"CorpusDelta ranked {count} complete authoritative identities for metric a."
        ),
        citation_ids=[match.citation_ids[0] for match in matches],
        coverage=AskTemporalRankingCoverage(
            editions_in_scope=[2024, 2025, 2026],
            total_series=count,
            grouped_identities=count,
            eligible_continuous_identities=count,
            ranked_identities=count,
            returned_identities=count,
            omitted_identities=0,
            truncated=False,
            excluded_discontinuous_or_incomplete=0,
            excluded_invalid_numeric=0,
        ),
        matches=matches,
        limitations=[],
    )


def test_ranking_brief_is_bounded_and_marks_only_rank_one_as_largest() -> None:
    analysis = ranking_analysis(12)
    facts = [
        AskDeterministicFact(
            fact_id=f"ranking-change:series:{rank}",
            fact_type="TEMPORAL_DERIVED_CHANGE",
            statement=(
                f"entity {rank} metric a changed from 10 to {match.latest_value} "
                f"({match.signed_delta_display})."
            ),
            citation_ids=match.citation_ids,
        )
        for rank, match in enumerate(analysis.matches, start=1)
    ]
    citations = [citation(match.citation_ids[0]) for match in analysis.matches]
    authority = Authority(scope(), citations, facts, [], analysis)
    brief = AskAnswerComposer().compose(
        plan(AskIntent.CHANGE_RANKING, AskAuthorityKind.CHANGE_RANKING, [2024, 2025, 2026]),
        authority,
    )

    assert brief.shape == AskBriefShape.CHANGE_RANKING
    assert brief.direct_answer == (
        "Across 12 complete series, entity 1 had the largest increase in metric a: "
        "10 → 34 (+24) from 2024 to 2026."
    )
    assert brief.key_findings[0].statement == (
        "#1 entity 1 · metric a: 10 → 34 (+24) from 2024 to 2026."
    )
    assert len(brief.key_findings) == 3
    assert brief.key_findings[0].salience == [AskSalienceLabel.LARGEST_INCREASE]
    assert brief.key_findings[1].salience == [AskSalienceLabel.NOTABLE_CHANGE]
    block = brief.blocks[0]
    assert block.kind == AskBriefBlockKind.RANKED_CHANGES
    assert len(block.items) == MAX_BLOCK_ITEMS
    assert block.note == f"{MAX_BLOCK_ITEMS} of 12 ranked series shown"
    assert block.items[0].value_display == "+24"
    assert block.title.startswith("Ranked by largest increase in metric a")


# -- document and structured ---------------------------------------------------------------


def test_document_brief_quotes_strongest_excerpt_and_does_not_conclude() -> None:
    citations = [
        citation("chunk:one", excerpt="First supported statement about the topic."),
        citation("chunk:two", year=2025, excerpt="Second supported statement."),
    ]
    authority = Authority(scope(), citations, [], [], None)
    brief = AskAnswerComposer().compose(
        plan(AskIntent.DOCUMENT_LOOKUP, AskAuthorityKind.DOCUMENT_EVIDENCE, [2024, 2025, 2026]),
        authority,
    )

    assert brief.shape == AskBriefShape.DOCUMENT_EVIDENCE
    assert brief.direct_answer.startswith("2 relevant passages were retrieved from 1 document(s)")
    assert "First supported statement about the topic." in brief.direct_answer
    assert [finding.citation_ids for finding in brief.key_findings] == [
        ["chunk:one"],
        ["chunk:two"],
    ]
    assert all(finding.salience == [] for finding in brief.key_findings)
    assert [block.kind for block in brief.blocks] == [
        AskBriefBlockKind.EXCERPTS,
        AskBriefBlockKind.DOCUMENT_CONTEXT,
    ]
    assert brief.coverage.complete is None
    assert brief.coverage.missing_editions == [2024]


def test_structured_brief_renders_rows_from_authority_owned_values() -> None:
    row = citation(
        "table:one:0",
        authority_type="STRUCTURED_TABLE",
        structured_data={"Recommendation": "Improve the sample interface.", "Who": "Working group"},
    )
    authority = Authority(scope([2026]), [row], [], [], None, bounded=True)
    brief = AskAnswerComposer().compose(
        plan(AskIntent.STRUCTURED_TABLE_LOOKUP, AskAuthorityKind.STRUCTURED_TABLE, [2026]),
        authority,
    )

    assert brief.shape == AskBriefShape.STRUCTURED_TABLE
    assert (
        "Recommendation: Improve the sample interface.; Who: Working group" in brief.direct_answer
    )
    assert brief.blocks[0].kind == AskBriefBlockKind.TABLE_ROWS
    assert brief.coverage.bounded is True


# -- empty, plan, invariants -------------------------------------------------------------------


def test_empty_authority_brief_states_the_typed_gap_without_inventing_findings() -> None:
    authority = Authority(
        scope(), [], [], ["No matching structural evolution authority was found."], None
    )
    brief = AskAnswerComposer().compose(
        plan(
            AskIntent.MULTI_EDITION_EVOLUTION,
            AskAuthorityKind.MULTI_EDITION_EVOLUTION,
            [2024, 2025, 2026],
        ),
        authority,
    )
    assert brief.headline == "No supporting authority"
    assert brief.key_findings[0].salience == [AskSalienceLabel.EVIDENCE_GAP]
    assert brief.evidence_ids == []
    assert brief.blocks == []


def test_plan_brief_carries_the_actionable_message_only() -> None:
    failed = AskPlan(
        intent=AskIntent.CHANGE_RANKING,
        intent_label="label",
        authority=AskAuthorityKind.CHANGE_RANKING,
        authority_label="label",
        temporal_scope=AskTemporalScopeKind.MULTI_EDITION,
        temporal_scope_label="label",
        status=AskPlanStatus.CLARIFICATION_REQUIRED,
        reason=AskPlanReason.AMBIGUOUS_METRIC,
        actionable_message="Name exactly one metric.",
    )
    brief = AskAnswerComposer().compose_plan_brief(failed, scope())
    assert brief.shape == AskBriefShape.CLARIFICATION
    assert brief.direct_answer == "Name exactly one metric."
    assert brief.key_findings == [] and brief.blocks == []


def test_briefs_are_bounded_deterministic_and_free_of_unsupported_significance() -> None:
    analysis, facts, citations = table_analysis()
    many_changes = [
        change.model_copy(update={"fact_id": f"cell:{index}", "normalized_row_key": f"row {index}"})
        for index, change in enumerate(analysis.tables[0].key_changes * 5)
    ]
    table = analysis.tables[0].model_copy(update={"key_changes": many_changes})
    wide = analysis.model_copy(update={"tables": [table]})
    authority = Authority(
        scope([2025, 2026]), citations, facts, ["Bounded to matching rows."], wide
    )
    ask_plan = plan(AskIntent.PAIRWISE_CHANGE, AskAuthorityKind.PAIRWISE_COMPARISON, [2025, 2026])

    first = AskAnswerComposer().compose(ask_plan, authority)
    second = AskAnswerComposer().compose(ask_plan, authority)

    assert first == second
    assert len(first.key_findings) <= 6
    assert all(len(block.items) <= MAX_BLOCK_ITEMS for block in first.blocks)
    assert (
        len(
            [
                finding
                for finding in first.key_findings
                if finding.salience != [AskSalienceLabel.EVIDENCE_GAP]
            ]
        )
        <= MAX_KEY_FINDINGS
    )
    for text in all_strings(first):
        assert not FORBIDDEN.search(text), text
    known = {item.citation_id for item in citations}
    assert set(first.evidence_ids) <= known
    assert all(set(finding.citation_ids) <= known for finding in first.key_findings)


@pytest.mark.parametrize("bounded", [False, True])
def test_coverage_bounded_flag_follows_authority(bounded: bool) -> None:
    authority = Authority(scope(), [citation("chunk:one")], [], [], None, bounded=bounded)
    brief = AskAnswerComposer().compose(
        plan(AskIntent.DOCUMENT_LOOKUP, AskAuthorityKind.DOCUMENT_EVIDENCE, [2024, 2025, 2026]),
        authority,
    )
    assert brief.coverage.bounded is bounded


def test_ranking_direct_answer_never_echoes_the_raw_operator_enum() -> None:
    analysis = ranking_analysis(2).model_copy(
        update={"deterministic_summary": "CorpusDelta ranked 2 identities by LARGEST_INCREASE."}
    )
    citations = [citation(match.citation_ids[0]) for match in analysis.matches]
    brief = AskAnswerComposer().compose(
        plan(AskIntent.CHANGE_RANKING, AskAuthorityKind.CHANGE_RANKING, [2024, 2025, 2026]),
        Authority(scope(), citations, [], [], analysis),
    )
    assert "LARGEST_INCREASE" not in brief.direct_answer
    assert brief.direct_answer.startswith(
        "Across 2 complete series, entity 1 had the largest increase"
    )


IMPLEMENTATION_TERMS = re.compile(
    r"LARGEST_INCREASE|LARGEST_DECREASE|LARGEST_ABSOLUTE_CHANGE|M5 trend|M5 TREND|"
    r"identity or identities|first-to-latest change"
)


def test_user_facing_brief_text_has_no_implementation_terms() -> None:
    analysis = ranking_analysis(3)
    citations = [citation(match.citation_ids[0]) for match in analysis.matches]
    ranking = AskAnswerComposer().compose(
        plan(AskIntent.CHANGE_RANKING, AskAuthorityKind.CHANGE_RANKING, [2024, 2025, 2026]),
        Authority(scope(), citations, [], [], analysis),
    )
    values = ("10", "15", "20")
    numeric = AskAnswerComposer().compose(
        plan(AskIntent.NUMERIC_SERIES, AskAuthorityKind.NUMERIC_SERIES, [2024, 2025, 2026]),
        Authority(
            scope(),
            [citation(f"m5:series:a:{year}", year=year) for year in (2024, 2025, 2026)],
            numeric_facts(values),
            [],
            numeric_analysis(values, "INCREASING"),
        ),
    )
    for brief in (ranking, numeric):
        for text in all_strings(brief):
            assert not IMPLEMENTATION_TERMS.search(text), text
    # Deterministic values, years and deltas are copied verbatim from authority fields.
    assert ranking.blocks[0].items[0].value_display == analysis.matches[0].signed_delta_display
    assert "10 → 16 (+6) from 2024 to 2026" in ranking.direct_answer
