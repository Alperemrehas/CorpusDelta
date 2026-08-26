import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from corpusdelta.core.config import Settings
from corpusdelta.models.comparison import ComparisonEvidence, ComparisonItem
from corpusdelta.schemas.ask import (
    AskAnswerType,
    AskModelOutput,
    AskRequest,
    AskResolvedScope,
    AskScope,
    AskScopeMode,
    AskStatus,
    AskTemporalPattern,
    AskTemporalRankingIntent,
    AskValidationState,
)
from corpusdelta.schemas.temporal_analysis import FamilyTemporalAnalysis
from corpusdelta.schemas.temporal_lineage import (
    NumericPointKind,
    NumericTemporalPoint,
    NumericTemporalSeries,
    NumericTrend,
    TemporalAuthorityReference,
    TemporalLineageBreak,
    TemporalLineageResult,
)
from corpusdelta.schemas.temporal_plan import TemporalAnalysisPlan, TemporalEdition, TemporalPair
from corpusdelta.services.ask import (
    AskAuthority,
    AskService,
    AskValidationError,
    validate_ask_output,
)
from corpusdelta.services.ask_temporal_analytics import (
    AskTemporalAnalyticsService,
    resolve_numeric_series,
    resolve_pattern_metric,
    resolve_temporal_pattern,
    resolve_temporal_ranking,
)


def uid(value: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"ask-temporal:{value}")


class Repository:
    def __init__(self, items: dict[uuid.UUID, list[ComparisonItem]]) -> None:
        self.items = items

    def all_items_with_evidence(self, comparison_id: uuid.UUID) -> list[ComparisonItem]:
        return list(reversed(self.items[comparison_id]))


def comparison_item(
    name: str, comparison_id: uuid.UUID, source: str, target: str
) -> ComparisonItem:
    item = ComparisonItem(
        id=uid(f"item:{name}"),
        comparison_id=comparison_id,
        item_key=name,
        item_type="NUMERIC",
        source_table_id=uid(f"table:{source}"),
        target_table_id=uid(f"table:{target}"),
        alignment_method="EXACT",
        alignment_score=1.0,
        change_type="MODIFIED",
        result={"schema_version": 1},
        ordinal=1,
    )
    item.evidence.extend(
        [
            ComparisonEvidence(
                id=uid(f"evidence:{name}:{side}"),
                comparison_item_id=item.id,
                side=side,
                document_id=uid(f"document:{document}"),
                table_id=uid(f"table:{document}"),
                page_numbers=[page],
                doc_item_refs=[],
                locator={"cell": name},
                snapshot={"raw_value": str(page * 10)},
            )
            for side, document, page in (("SOURCE", source, 1), ("TARGET", target, 2))
        ]
    )
    return item


def authority(item: ComparisonItem) -> TemporalAuthorityReference:
    return TemporalAuthorityReference(
        comparison_id=item.comparison_id,
        comparison_item_id=item.id,
        evidence_ids=tuple(evidence.id for evidence in item.evidence),
    )


def temporal_fixture(
    values: tuple[str, str, str],
    trend: NumericTrend,
    *,
    split: bool = False,
) -> tuple[FamilyTemporalAnalysis, Repository, dict[uuid.UUID, SimpleNamespace]]:
    first_id, second_id = uid("comparison:ab"), uid("comparison:bc")
    first = comparison_item("ab", first_id, "a", "b")
    second = comparison_item("bc", second_id, "b", "c")
    documents = {
        uid(f"document:{name}"): SimpleNamespace(
            id=uid(f"document:{name}"),
            title=f"Annual Report {year}",
            family_key="annual_report",
            year=year,
        )
        for name, year in (("a", 2024), ("b", 2025), ("c", 2026))
    }
    points = [
        NumericTemporalPoint(
            document_id=uid("document:a"),
            year=2024,
            table_id=uid("table:a"),
            value=values[0],
            raw_value=values[0],
            kind=NumericPointKind.NUMBER,
            authority=authority(first),
        ),
        NumericTemporalPoint(
            document_id=uid("document:b"),
            year=2025,
            table_id=uid("table:b"),
            value=values[1],
            raw_value=values[1],
            kind=NumericPointKind.NUMBER,
            authority=authority(first),
        ),
        NumericTemporalPoint(
            document_id=uid("document:c"),
            year=2026,
            table_id=uid("table:c"),
            value=values[2],
            raw_value=values[2],
            kind=NumericPointKind.NUMBER,
            authority=authority(second),
        ),
    ]
    if split:
        series = (
            NumericTemporalSeries(
                series_id="a" * 64,
                normalized_row_key="entity a",
                normalized_column="metric a",
                points=tuple(points[:2]),
                trend=NumericTrend.INCREASING,
                authority=(authority(first),),
            ),
            NumericTemporalSeries(
                series_id="b" * 64,
                normalized_row_key="entity a",
                normalized_column="metric a",
                points=(points[2],),
                trend=NumericTrend.INDETERMINATE,
                authority=(authority(second),),
            ),
        )
        breaks = (
            TemporalLineageBreak(
                break_type="PLAN_BOUNDARY",
                source_document_id=uid("document:b"),
                source_year=2025,
                target_document_id=uid("document:c"),
                target_year=2026,
                reason="MISSING",
            ),
        )
    else:
        series = (
            NumericTemporalSeries(
                series_id="a" * 64,
                normalized_row_key="entity a",
                normalized_column="metric a",
                points=tuple(points),
                trend=trend,
                authority=(authority(first), authority(second)),
            ),
        )
        breaks = ()
    timeline = TemporalAnalysisPlan(
        family_key="annual_report",
        editions=[
            TemporalEdition(
                document_id=uid(f"document:{name}"), year=year, snapshot_fingerprint="s" * 64
            )
            for name, year in (("a", 2024), ("b", 2025), ("c", 2026))
        ],
        pairs=[
            TemporalPair(
                source_document_id=uid("document:a"),
                source_year=2024,
                target_document_id=uid("document:b"),
                target_year=2025,
                source_snapshot_fingerprint="s" * 64,
                target_snapshot_fingerprint="s" * 64,
                comparison_config_fingerprint="c" * 64,
                comparison_id=first_id,
                comparison_state="READY",
            ),
            TemporalPair(
                source_document_id=uid("document:b"),
                source_year=2025,
                target_document_id=uid("document:c"),
                target_year=2026,
                source_snapshot_fingerprint="s" * 64,
                target_snapshot_fingerprint="s" * 64,
                comparison_config_fingerprint="c" * 64,
                comparison_id=None if split else second_id,
                comparison_state="MISSING" if split else "READY",
            ),
        ],
        temporal_plan_version=1,
        temporal_plan_fingerprint="p" * 64,
    )
    lineage = TemporalLineageResult(
        family_key="annual_report",
        temporal_plan_fingerprint="p" * 64,
        temporal_lineage_version=1,
        temporal_lineage_fingerprint="l" * 64,
        structural_lineages=(),
        numeric_series=series,
        breaks=breaks,
    )
    return (
        FamilyTemporalAnalysis(family_key="annual_report", timeline=timeline, lineage=lineage),
        Repository({first_id: [first], second_id: [second]}),
        documents,
    )


def with_series(
    temporal: FamilyTemporalAnalysis, *series: NumericTemporalSeries
) -> FamilyTemporalAnalysis:
    return temporal.model_copy(
        update={"lineage": temporal.lineage.model_copy(update={"numeric_series": tuple(series)})}
    )


def renamed_series(
    series: NumericTemporalSeries,
    *,
    identity: str,
    row: str,
    column: str,
    trend: NumericTrend | None = None,
    points: tuple[NumericTemporalPoint, ...] | None = None,
) -> NumericTemporalSeries:
    return series.model_copy(
        update={
            "series_id": identity * 64,
            "normalized_row_key": row,
            "normalized_column": column,
            "trend": trend or series.trend,
            "points": points or series.points,
        }
    )


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (
            "Which entities consistently increased across the available editions?",
            AskTemporalPattern.CONSISTENTLY_INCREASING,
        ),
        (
            "Which entities consistently decreased across the available editions?",
            AskTemporalPattern.CONSISTENTLY_DECREASING,
        ),
        (
            "Which entities reversed direction across the available editions?",
            AskTemporalPattern.REVERSAL,
        ),
    ],
)
def test_pattern_resolver_maps_only_supported_m5_trends(
    question: str, expected: AskTemporalPattern
) -> None:
    resolution = resolve_temporal_pattern(question)
    assert resolution.pattern == expected
    assert resolution.invalid is False


def test_pattern_resolver_fails_closed_for_conflict_and_unsupported_pattern() -> None:
    conflict = resolve_temporal_pattern(
        "Which entities consistently increased and consistently decreased across editions?"
    )
    assert conflict.pattern is None
    assert conflict.invalid is True
    unsupported = resolve_temporal_pattern(
        "Which entities stayed stable across the available editions?"
    )
    assert unsupported.pattern is None
    assert unsupported.invalid is False


def test_pattern_projection_filters_complete_identities_by_existing_m5_trend() -> None:
    temporal, repository, documents = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    first = temporal.lineage.numeric_series[0]
    second = renamed_series(first, identity="b", row="entity b", column="metric a")
    decreasing = renamed_series(
        first,
        identity="c",
        row="entity c",
        column="metric a",
        trend=NumericTrend.DECREASING,
    )
    temporal = with_series(temporal, decreasing, second, first)

    result = AskTemporalAnalyticsService(
        repository_factory=lambda _session: repository
    ).build_pattern(
        MagicMock(spec=Session),
        temporal,
        AskTemporalPattern.CONSISTENTLY_INCREASING,
        "Which entities consistently increased across the available editions?",
        documents,  # type: ignore[arg-type]
        max_rows=25,
    )

    assert result is not None
    assert result.analysis.kind == "MULTI_EDITION_PATTERN_ANALYSIS"
    assert result.analysis.coverage.total_series == 3  # type: ignore[union-attr]
    assert result.analysis.coverage.matched_identities == 2  # type: ignore[union-attr]
    assert [match.entity_label for match in result.analysis.matches] == [  # type: ignore[union-attr]
        "entity a",
        "entity b",
    ]
    assert all(
        point.evidence for match in result.analysis.matches for point in match.segment.points
    )  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("trend", "pattern"),
    [
        (NumericTrend.DECREASING, AskTemporalPattern.CONSISTENTLY_DECREASING),
        (NumericTrend.REVERSAL, AskTemporalPattern.REVERSAL),
    ],
)
def test_pattern_projection_uses_existing_decreasing_and_reversal_classification(
    trend: NumericTrend, pattern: AskTemporalPattern
) -> None:
    temporal, repository, documents = temporal_fixture(("20", "15", "10"), trend)
    result = AskTemporalAnalyticsService(
        repository_factory=lambda _session: repository
    ).build_pattern(
        MagicMock(spec=Session),
        temporal,
        pattern,
        f"Which entities matched {pattern} across the available editions?",
        documents,  # type: ignore[arg-type]
        max_rows=25,
    )
    assert result is not None
    assert result.analysis.coverage.matched_identities == 1  # type: ignore[union-attr]
    assert result.analysis.matches[0].trend == trend  # type: ignore[union-attr]


def test_indeterminate_complete_identity_never_matches_supported_pattern() -> None:
    temporal, repository, documents = temporal_fixture(
        ("10", "10", "10"), NumericTrend.INDETERMINATE
    )
    result = AskTemporalAnalyticsService(
        repository_factory=lambda _session: repository
    ).build_pattern(
        MagicMock(spec=Session),
        temporal,
        AskTemporalPattern.CONSISTENTLY_INCREASING,
        "Which entities consistently increased across editions?",
        documents,  # type: ignore[arg-type]
        max_rows=25,
    )
    assert result is not None
    assert result.analysis.coverage.eligible_continuous_identities == 1  # type: ignore[union-attr]
    assert result.analysis.coverage.matched_identities == 0  # type: ignore[union-attr]


def test_pattern_projection_excludes_split_missing_and_indeterminate_identities() -> None:
    temporal, repository, documents = temporal_fixture(
        ("10", "15", "20"), NumericTrend.INCREASING, split=True
    )
    complete_temporal, _, _ = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    complete = renamed_series(
        complete_temporal.lineage.numeric_series[0],
        identity="c",
        row="entity c",
        column="metric b",
    )
    temporal = with_series(temporal, *temporal.lineage.numeric_series, complete)

    result = AskTemporalAnalyticsService(
        repository_factory=lambda _session: repository
    ).build_pattern(
        MagicMock(spec=Session),
        temporal,
        AskTemporalPattern.CONSISTENTLY_INCREASING,
        "Which entities consistently increased across the available editions?",
        documents,  # type: ignore[arg-type]
        max_rows=25,
    )

    assert result is not None
    analysis = result.analysis
    assert analysis.kind == "MULTI_EDITION_PATTERN_ANALYSIS"
    # The plan boundary prevents every identity from claiming complete scoped continuity.
    assert analysis.coverage.matched_identities == 0  # type: ignore[union-attr]
    assert analysis.coverage.excluded_discontinuous_or_incomplete == 2  # type: ignore[union-attr]


def test_pattern_metric_restriction_and_ambiguous_metric_fail_closed() -> None:
    temporal, _, _ = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    first = temporal.lineage.numeric_series[0]
    second = renamed_series(first, identity="b", row="entity b", column="metric b")
    series = (first, second)

    assert (
        resolve_pattern_metric(
            "Which entities consistently increased for Metric A across editions?", series
        ).metric
        == "metric a"
    )
    ambiguous = resolve_pattern_metric(
        "Which entities consistently increased for Metric A and Metric B across editions?",
        series,
    )
    assert ambiguous.invalid is True
    unresolved = resolve_pattern_metric(
        "Which entities consistently increased for Metric C across editions?", series
    )
    assert unresolved.invalid is True


def test_pattern_projection_applies_unique_metric_restriction() -> None:
    temporal, repository, documents = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    first = temporal.lineage.numeric_series[0]
    temporal = with_series(
        temporal,
        first,
        renamed_series(first, identity="b", row="entity b", column="metric b"),
    )
    result = AskTemporalAnalyticsService(
        repository_factory=lambda _session: repository
    ).build_pattern(
        MagicMock(spec=Session),
        temporal,
        AskTemporalPattern.CONSISTENTLY_INCREASING,
        "Which entities consistently increased for Metric A across editions?",
        documents,  # type: ignore[arg-type]
        max_rows=25,
    )
    assert result is not None
    assert result.analysis.metric_label == "metric a"  # type: ignore[union-attr]
    assert [match.metric_label for match in result.analysis.matches] == [  # type: ignore[union-attr]
        "metric a"
    ]


def test_pattern_full_count_precedes_response_bound() -> None:
    temporal, repository, documents = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    first = temporal.lineage.numeric_series[0]
    temporal = with_series(
        temporal,
        first,
        renamed_series(first, identity="b", row="entity b", column="metric a"),
    )
    result = AskTemporalAnalyticsService(
        repository_factory=lambda _session: repository
    ).build_pattern(
        MagicMock(spec=Session),
        temporal,
        AskTemporalPattern.CONSISTENTLY_INCREASING,
        "Which entities consistently increased across editions?",
        documents,  # type: ignore[arg-type]
        max_rows=1,
    )

    assert result is not None
    coverage = result.analysis.coverage  # type: ignore[union-attr]
    assert coverage.matched_identities == 2
    assert coverage.returned_identities == 1
    assert coverage.omitted_identities == 1
    assert coverage.truncated is True


def test_pattern_model_bound_does_not_reduce_deterministic_projection() -> None:
    temporal, repository, documents = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    first = temporal.lineage.numeric_series[0]
    temporal = with_series(
        temporal,
        first,
        renamed_series(first, identity="b", row="entity b", column="metric a"),
    )
    projection = AskTemporalAnalyticsService(
        repository_factory=lambda _session: repository
    ).build_pattern(
        MagicMock(spec=Session),
        temporal,
        AskTemporalPattern.CONSISTENTLY_INCREASING,
        "Which entities consistently increased across editions?",
        documents,  # type: ignore[arg-type]
        max_rows=25,
    )
    assert projection is not None
    analysis = projection.analysis
    service = AskService(Settings(ask_max_analysis_model_rows=1))
    aliases = {
        citation.citation_id: f"citation-{index}"
        for index, citation in enumerate(projection.citations, start=1)
    }
    packet = service._temporal_pattern_model_packet(
        "Which entities consistently increased across editions?",
        analysis,  # type: ignore[arg-type]
        [
            citation.model_copy(update={"citation_id": aliases[citation.citation_id]})
            for citation in projection.citations
        ],
        aliases,
    )
    assert analysis.coverage.matched_identities == 2  # type: ignore[union-attr]
    assert len(analysis.matches) == 2  # type: ignore[union-attr]
    assert len(packet["matches"]) == 1


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (
            "Which entities had the largest increase for Metric A?",
            AskTemporalRankingIntent.LARGEST_INCREASE,
        ),
        (
            "Which entities had the biggest increase for Metric A?",
            AskTemporalRankingIntent.LARGEST_INCREASE,
        ),
        (
            "Which entities had the largest decrease for Metric A?",
            AskTemporalRankingIntent.LARGEST_DECREASE,
        ),
        (
            "Which entities had the biggest decrease for Metric A?",
            AskTemporalRankingIntent.LARGEST_DECREASE,
        ),
        (
            "Which entities changed most for Metric A?",
            AskTemporalRankingIntent.LARGEST_ABSOLUTE_CHANGE,
        ),
        (
            "Which entities changed the most in Metric A across the available editions?",
            AskTemporalRankingIntent.LARGEST_ABSOLUTE_CHANGE,
        ),
        (
            "Which entities had the largest change in Metric A?",
            AskTemporalRankingIntent.LARGEST_ABSOLUTE_CHANGE,
        ),
        (
            "Which entities had the biggest change in Metric A?",
            AskTemporalRankingIntent.LARGEST_ABSOLUTE_CHANGE,
        ),
        (
            "Which entities increased the most in Metric A?",
            AskTemporalRankingIntent.LARGEST_INCREASE,
        ),
        (
            "Which entities decreased the most in Metric A?",
            AskTemporalRankingIntent.LARGEST_DECREASE,
        ),
    ],
)
def test_ranking_resolver_is_bounded_and_conflicts_fail_closed(
    question: str, expected: AskTemporalRankingIntent
) -> None:
    assert resolve_temporal_ranking(question).intent == expected
    conflict = resolve_temporal_ranking(
        "Which entities had the largest increase and largest decrease for Metric A?"
    )
    assert conflict.intent is None
    assert conflict.invalid is True


@pytest.mark.parametrize(
    ("intent", "expected"),
    [
        (AskTemporalRankingIntent.LARGEST_INCREASE, ["entity b", "entity a"]),
        (AskTemporalRankingIntent.LARGEST_DECREASE, ["entity c"]),
        (AskTemporalRankingIntent.LARGEST_ABSOLUTE_CHANGE, ["entity c", "entity b", "entity a"]),
    ],
)
def test_ranking_uses_exact_first_latest_delta_and_stable_order(
    intent: AskTemporalRankingIntent, expected: list[str]
) -> None:
    temporal, repository, documents = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    first = temporal.lineage.numeric_series[0]
    bigger = renamed_series(
        first,
        identity="b",
        row="entity b",
        column="metric a",
        points=tuple(
            point.model_copy(update={"value": value, "raw_value": value})
            for point, value in zip(first.points, ("10", "20", "30"), strict=True)
        ),
    )
    decrease = renamed_series(
        first,
        identity="c",
        row="entity c",
        column="metric a",
        trend=NumericTrend.DECREASING,
        points=tuple(
            point.model_copy(update={"value": value, "raw_value": value})
            for point, value in zip(first.points, ("40", "20", "5"), strict=True)
        ),
    )
    temporal = with_series(temporal, decrease, bigger, first)
    result = AskTemporalAnalyticsService(
        repository_factory=lambda _session: repository
    ).build_ranking(
        MagicMock(spec=Session),
        temporal,
        intent,
        "Which entities changed most for Metric A across editions?",
        documents,
        max_rows=25,  # type: ignore[arg-type]
    )
    assert result is not None
    analysis = result.analysis
    assert analysis.kind == "MULTI_EDITION_CHANGE_RANKING"
    assert [match.entity_label for match in analysis.matches] == expected  # type: ignore[union-attr]
    identity_word = "identity" if len(expected) == 1 else "identities"
    assert analysis.deterministic_summary == (  # type: ignore[union-attr]
        f"CorpusDelta ranked {len(expected)} complete authoritative {identity_word} "
        f"for metric a by {intent}."
    )
    if intent == AskTemporalRankingIntent.LARGEST_ABSOLUTE_CHANGE:
        assert analysis.matches[0].signed_delta == "-35"  # type: ignore[union-attr]
        assert analysis.matches[0].absolute_delta == "35"  # type: ignore[union-attr]
    assert all(point.evidence for match in analysis.matches for point in match.segment.points)  # type: ignore[union-attr]


def test_ranking_counts_complete_population_before_bounds_and_formats_percent_points() -> None:
    temporal, repository, documents = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    first = temporal.lineage.numeric_series[0]
    percent = renamed_series(
        first,
        identity="b",
        row="entity b",
        column="metric a",
        points=tuple(
            point.model_copy(update={"kind": NumericPointKind.PERCENT}) for point in first.points
        ),
    )
    temporal = with_series(
        temporal, percent, renamed_series(percent, identity="c", row="entity c", column="metric a")
    )
    result = AskTemporalAnalyticsService(
        repository_factory=lambda _session: repository
    ).build_ranking(
        MagicMock(spec=Session),
        temporal,
        AskTemporalRankingIntent.LARGEST_INCREASE,
        "Which entities had the largest increase for Metric A across editions?",
        documents,
        max_rows=1,  # type: ignore[arg-type]
    )
    assert result is not None
    analysis = result.analysis
    assert analysis.coverage.ranked_identities == 2  # type: ignore[union-attr]
    assert analysis.coverage.returned_identities == 1  # type: ignore[union-attr]
    assert analysis.coverage.truncated is True  # type: ignore[union-attr]
    assert analysis.matches[0].signed_delta_display == "10.00 percentage points"  # type: ignore[union-attr]


def test_ranking_requires_one_explicit_unique_metric() -> None:
    temporal, repository, documents = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    first = temporal.lineage.numeric_series[0]
    temporal = with_series(
        temporal,
        first,
        renamed_series(first, identity="b", row="entity b", column="metric b"),
    )
    service = AskTemporalAnalyticsService(repository_factory=lambda _session: repository)
    assert (
        service.build_ranking(
            MagicMock(spec=Session),
            temporal,
            AskTemporalRankingIntent.LARGEST_INCREASE,
            "Which entities had the largest increase across the available editions?",
            documents,  # type: ignore[arg-type]
            max_rows=25,
        )
        is None
    )
    assert (
        service.build_ranking(
            MagicMock(spec=Session),
            temporal,
            AskTemporalRankingIntent.LARGEST_INCREASE,
            "Which entities had the largest increase for Metric A and Metric B across editions?",
            documents,  # type: ignore[arg-type]
            max_rows=25,
        )
        is None
    )


def test_ranking_validation_rejects_an_opposite_signed_derived_change() -> None:
    temporal, repository, documents = temporal_fixture(("40", "20", "5"), NumericTrend.DECREASING)
    projection = AskTemporalAnalyticsService(
        repository_factory=lambda _session: repository
    ).build_ranking(
        MagicMock(spec=Session),
        temporal,
        AskTemporalRankingIntent.LARGEST_ABSOLUTE_CHANGE,
        "Which entities changed most for Metric A across editions?",
        documents,  # type: ignore[arg-type]
        max_rows=25,
    )
    assert projection is not None
    authority_value = AskAuthority(
        answer_type=AskAnswerType.NUMERIC_TEMPORAL,
        scope=AskResolvedScope(
            mode=AskScopeMode.FAMILY,
            family_key="annual_report",
            document_ids=list(documents),
            years=[2024, 2025, 2026],
        ),
        citations=projection.citations,
        facts=projection.facts,
        analysis=projection.analysis,
    )
    with pytest.raises(AskValidationError, match="unsupported derived temporal change"):
        validate_ask_output(
            AskModelOutput(
                answer="Entity A changed +35 across the scoped editions.",
                citation_ids=[projection.citations[0].citation_id],
            ),
            authority_value,
        )


@pytest.mark.parametrize(
    ("values", "trend"),
    [
        (("10", "15", "20"), NumericTrend.INCREASING),
        (("20", "15", "10"), NumericTrend.DECREASING),
        (("10", "15", "12"), NumericTrend.REVERSAL),
    ],
)
def test_projection_preserves_m5_points_trend_and_exact_point_evidence(
    values: tuple[str, str, str], trend: NumericTrend
) -> None:
    temporal, repository, documents = temporal_fixture(values, trend)
    service = AskTemporalAnalyticsService(repository_factory=lambda _session: repository)

    result = service.build(
        MagicMock(spec=Session),
        temporal,
        "How did Metric A evolve for Entity A across the available editions?",
        documents,  # type: ignore[arg-type]
    )

    assert result is not None
    assert result.analysis.kind == "MULTI_EDITION_NUMERIC_ANALYSIS"
    assert [point.value for point in result.analysis.segments[0].points] == list(values)
    assert result.analysis.segments[0].trend == trend
    assert result.analysis.coverage.continuity_complete is True
    assert [citation.year for citation in result.citations] == [2024, 2025, 2026]
    assert all(
        citation.document_id == point.document_id
        for point in result.analysis.segments[0].points
        for citation in result.citations
        if citation.citation_id in point.citation_ids
    )
    assert [citation.page_numbers for citation in result.citations] == [[1], [2], [2]]


def test_projection_keeps_independent_segments_and_plan_boundary() -> None:
    temporal, repository, documents = temporal_fixture(
        ("10", "15", "12"), NumericTrend.INDETERMINATE, split=True
    )
    service = AskTemporalAnalyticsService(repository_factory=lambda _session: repository)

    result = service.build(
        MagicMock(spec=Session),
        temporal,
        "How did Metric A evolve for Entity A across the available editions?",
        documents,  # type: ignore[arg-type]
    )

    assert result is not None
    assert [segment.series_id for segment in result.analysis.segments] == ["a" * 64, "b" * 64]
    assert result.analysis.coverage.segment_count == 2
    assert result.analysis.coverage.continuity_complete is False
    assert result.analysis.boundaries[0].reason == "MISSING"
    assert "independent" in result.analysis.deterministic_summary


def test_projection_is_deterministic_and_returns_none_without_matching_series() -> None:
    temporal, repository, documents = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    service = AskTemporalAnalyticsService(repository_factory=lambda _session: repository)

    first = service.build(
        MagicMock(spec=Session),
        temporal,
        "How did Metric A evolve for Entity A across the available editions?",
        documents,  # type: ignore[arg-type]
    )
    second = service.build(
        MagicMock(spec=Session),
        temporal,
        "How did Metric A evolve for Entity A across the available editions?",
        documents,  # type: ignore[arg-type]
    )

    assert first == second
    assert (
        service.build(
            MagicMock(spec=Session),
            temporal,
            "How did Metric B evolve for Entity B across the available editions?",
            documents,  # type: ignore[arg-type]
        )
        is None
    )


def test_series_resolution_requires_unique_entity_and_metric_identity() -> None:
    temporal, _, _ = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    base = temporal.lineage.numeric_series[0]
    entity_b = base.model_copy(update={"series_id": "b" * 64, "normalized_row_key": "entity b"})
    metric_b = base.model_copy(update={"series_id": "c" * 64, "normalized_column": "metric b"})
    series = (base, entity_b, metric_b)

    resolved = resolve_numeric_series(
        "How did Metric A evolve for Entity A across the available editions?", series
    )

    assert resolved is not None
    assert resolved.normalized_row_key == "entity a"
    assert resolved.normalized_column == "metric a"
    assert resolved.series == (base,)
    assert (
        resolve_numeric_series(
            "How did Metric A evolve for Entity B across the available editions?",
            (base,),
        )
        is None
    )
    assert (
        resolve_numeric_series(
            "How did Metric B evolve for Entity A across the available editions?",
            (base,),
        )
        is None
    )


def test_series_resolution_fails_closed_for_metric_or_entity_only_overlap() -> None:
    temporal, _, _ = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    base = temporal.lineage.numeric_series[0]

    assert (
        resolve_numeric_series(
            "How did Metric A evolve for Entity B across the available editions?",
            (base,),
        )
        is None
    )
    assert (
        resolve_numeric_series(
            "How did Metric B evolve for Entity A across the available editions?",
            (base,),
        )
        is None
    )


def test_series_resolution_fails_closed_for_ambiguous_candidate() -> None:
    temporal, _, _ = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    base = temporal.lineage.numeric_series[0]
    entity_b = base.model_copy(update={"series_id": "b" * 64, "normalized_row_key": "entity b"})

    resolved = resolve_numeric_series(
        "How did Metric A evolve for Entity across the available editions?",
        (base, entity_b),
    )

    assert resolved is None


def test_model_bound_does_not_reduce_deterministic_projection() -> None:
    temporal, repository, documents = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)
    projection = AskTemporalAnalyticsService(repository_factory=lambda _session: repository).build(
        MagicMock(spec=Session),
        temporal,
        "How did Metric A evolve for Entity A across the available editions?",
        documents,  # type: ignore[arg-type]
    )
    assert projection is not None
    service = AskService(Settings(ask_max_analysis_model_rows=1))
    aliases = {
        citation.citation_id: f"citation-{index}"
        for index, citation in enumerate(projection.citations, start=1)
    }

    packet = service._temporal_model_packet(
        "How did Entity A Metric A evolve?",
        projection.analysis,
        projection.citations,
        aliases,
    )

    assert len(projection.analysis.segments[0].points) == 3
    assert sum(len(segment["points"]) for segment in packet["segments"]) == 1


def test_boundary_validation_and_model_degradation_preserve_projection() -> None:
    temporal, repository, documents = temporal_fixture(
        ("10", "15", "12"), NumericTrend.INDETERMINATE, split=True
    )
    projection = AskTemporalAnalyticsService(repository_factory=lambda _session: repository).build(
        MagicMock(spec=Session),
        temporal,
        "How did Metric A evolve for Entity A across the available editions?",
        documents,  # type: ignore[arg-type]
    )
    assert projection is not None
    authority = AskAuthority(
        answer_type=AskAnswerType.NUMERIC_TEMPORAL,
        scope=AskResolvedScope(
            mode=AskScopeMode.FAMILY,
            family_key="annual_report",
            document_ids=list(documents),
            years=[2024, 2025, 2026],
        ),
        citations=projection.citations,
        facts=projection.facts,
        limitations=projection.limitations,
        analysis=projection.analysis,
    )
    output = AskModelOutput(
        answer="The metric remained continuous throughout the available editions.",
        citation_ids=[projection.citations[0].citation_id],
    )

    with pytest.raises(AskValidationError, match="crosses or obscures"):
        validate_ask_output(output, authority)

    response = AskService._evidence_only(
        authority,
        AskValidationState.MODEL_UNAVAILABLE,
        ["Synthetic model unavailable"],
    )
    assert response.analysis == projection.analysis
    assert response.status == "EVIDENCE_ONLY"
    assert len(response.analysis.segments) == 2  # type: ignore[union-attr]


def test_targeted_no_match_returns_scoped_insufficient_authority_without_synthesis() -> None:
    temporal, _, documents = temporal_fixture(("10", "15", "20"), NumericTrend.INCREASING)

    class Service(AskService):
        def _resolve_scope(
            self, _session: object, _request: AskRequest
        ) -> tuple[list[object], AskResolvedScope]:  # type: ignore[override]
            return list(documents.values()), AskResolvedScope(
                mode=AskScopeMode.FAMILY,
                family_key="annual_report",
                document_ids=list(documents),
                years=[2024, 2025, 2026],
            )

        def _temporal(self, _session: object, _family_key: str) -> FamilyTemporalAnalysis:  # type: ignore[override]
            return temporal

        def _synthesize(self, *_args: object) -> object:  # type: ignore[override]
            raise AssertionError("no-match authority must not invoke synthesis")

    response = Service(Settings()).answer(
        MagicMock(spec=Session),
        AskRequest(
            question="How did Metric A evolve for Entity B across the available editions?",
            scope=AskScope(mode=AskScopeMode.FAMILY, family_key="annual_report"),
        ),
    )

    assert response.status == AskStatus.INSUFFICIENT_AUTHORITY
    assert response.answer_type == AskAnswerType.NUMERIC_TEMPORAL
    assert response.analysis is None
    assert any("selected family and edition scope" in value for value in response.limitations)
    assert any("does not establish" in value for value in response.limitations)
    assert all("absent from the corpus" not in value for value in response.limitations)
