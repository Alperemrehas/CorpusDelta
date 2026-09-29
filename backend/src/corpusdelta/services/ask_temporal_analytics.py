import json
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal, Protocol

from sqlalchemy.orm import Session

from corpusdelta.models.comparison import ComparisonItem
from corpusdelta.models.document import Document
from corpusdelta.repositories.comparisons import ComparisonRepository
from corpusdelta.schemas.ask import (
    AskAnalysisEvidenceReference,
    AskCitation,
    AskDeterministicFact,
    AskMultiEditionChangeRankingAnalysis,
    AskMultiEditionNumericAnalysis,
    AskMultiEditionPatternAnalysis,
    AskTemporalBoundary,
    AskTemporalCoverage,
    AskTemporalNumericPoint,
    AskTemporalNumericSegment,
    AskTemporalPattern,
    AskTemporalPatternCoverage,
    AskTemporalPatternMatch,
    AskTemporalRankingCoverage,
    AskTemporalRankingIntent,
    AskTemporalRankingMatch,
)
from corpusdelta.schemas.temporal_analysis import FamilyTemporalAnalysis
from corpusdelta.schemas.temporal_lineage import NumericTemporalSeries, NumericTrend
from corpusdelta.services.interpretation_numeric_policy import (
    NumericKind as PresentationNumericKind,
)
from corpusdelta.services.interpretation_numeric_policy import (
    render_authoritative_numeric_value,
)


class _TemporalAskRepository(Protocol):
    def all_items_with_evidence(self, comparison_id: uuid.UUID) -> list[ComparisonItem]: ...


@dataclass(frozen=True)
class AskTemporalProjectionResult:
    analysis: (
        AskMultiEditionNumericAnalysis
        | AskMultiEditionPatternAnalysis
        | AskMultiEditionChangeRankingAnalysis
    )
    citations: list[AskCitation]
    facts: list[AskDeterministicFact]
    limitations: list[str]


@dataclass(frozen=True)
class ResolvedNumericSeries:
    normalized_row_key: str
    normalized_column: str
    series: tuple[NumericTemporalSeries, ...]


@dataclass(frozen=True)
class ResolvedTemporalPattern:
    pattern: AskTemporalPattern | None
    invalid: bool = False


@dataclass(frozen=True)
class ResolvedPatternMetric:
    metric: str | None
    invalid: bool = False
    candidates: tuple[str, ...] = ()


NumericSeriesOutcome = Literal[
    "RESOLVED",
    "NO_SERIES",
    "NO_COLUMN",
    "MULTIPLE_COLUMNS",
    "MULTIPLE_ROWS",
    "ROW_NOT_FOUND",
]


@dataclass(frozen=True)
class NumericSeriesResolution:
    """Typed explanation of one deterministic series-identity resolution attempt."""

    outcome: NumericSeriesOutcome
    resolved: ResolvedNumericSeries | None = None
    column_candidates: tuple[str, ...] = ()
    row_candidates: tuple[str, ...] = ()


@dataclass(frozen=True)
class ResolvedTemporalRanking:
    intent: AskTemporalRankingIntent | None
    invalid: bool = False


_TOKEN = re.compile(r"[a-z0-9]+", re.IGNORECASE)
_MATCH_NOISE = {
    "an",
    "and",
    "available",
    "across",
    "consistently",
    "did",
    "direction",
    "edition",
    "editions",
    "evolve",
    "evolved",
    "evolution",
    "for",
    "how",
    "increase",
    "increased",
    "decrease",
    "decreased",
    "metric",
    "numeric",
    "of",
    "over",
    "percentage",
    "percent",
    "rate",
    "report",
    "reports",
    "result",
    "results",
    "score",
    "the",
    "to",
    "total",
    "trend",
    "value",
    "values",
}

# Pure question function words never identify a row or column; treating them as noise keeps
# residual matching focused on entity terms the user actually named.
_MATCH_NOISE |= {
    "what",
    "are",
    "is",
    "was",
    "were",
    "the",
    "of",
    "a",
    "which",
    "in",
    "to",
    "do",
    "does",
    "show",
    "me",
    "tell",
    "give",
    "list",
    "about",
    "please",
}

TREND_VERBS = {
    NumericTrend.INCREASING: "increased",
    NumericTrend.DECREASING: "decreased",
    NumericTrend.REVERSAL: "reversed direction",
    NumericTrend.INDETERMINATE: "showed no single direction",
}
TREND_WORDS = {
    NumericTrend.INCREASING: "increasing",
    NumericTrend.DECREASING: "decreasing",
    NumericTrend.REVERSAL: "a reversal",
    NumericTrend.INDETERMINATE: "indeterminate",
}
RANKING_WORDS = {
    AskTemporalRankingIntent.LARGEST_INCREASE: "largest increase",
    AskTemporalRankingIntent.LARGEST_DECREASE: "largest decrease",
    AskTemporalRankingIntent.LARGEST_ABSOLUTE_CHANGE: "largest absolute change",
}


def series_phrase(count: int, singular_verb: str, plural_verb: str) -> str:
    """Deterministic singular/plural wording for a count of series ("1 series was")."""

    return f"{count} series {singular_verb if count == 1 else plural_verb}"


_PATTERN_TRENDS = {
    AskTemporalPattern.CONSISTENTLY_INCREASING: NumericTrend.INCREASING,
    AskTemporalPattern.CONSISTENTLY_DECREASING: NumericTrend.DECREASING,
    AskTemporalPattern.REVERSAL: NumericTrend.REVERSAL,
}


def resolve_temporal_pattern(question: str) -> ResolvedTemporalPattern:
    """Resolve only the bounded temporal patterns owned by M5."""
    normalized = _normalized(question)
    increasing = bool(
        re.search(r"\bconsistently\s+(?:increase|increased|increasing|rose|rising)\b", normalized)
    )
    decreasing = bool(
        re.search(r"\bconsistently\s+(?:decrease|decreased|decreasing|fell|falling)\b", normalized)
    )
    reversal = bool(
        re.search(r"\b(?:reversal|reversed\s+direction|reverse\s+direction)\b", normalized)
    )
    matches = [
        pattern
        for pattern, matched in (
            (AskTemporalPattern.CONSISTENTLY_INCREASING, increasing),
            (AskTemporalPattern.CONSISTENTLY_DECREASING, decreasing),
            (AskTemporalPattern.REVERSAL, reversal),
        )
        if matched
    ]
    if len(matches) > 1:
        return ResolvedTemporalPattern(pattern=None, invalid=True)
    return ResolvedTemporalPattern(pattern=matches[0] if matches else None)


def resolve_temporal_ranking(question: str) -> ResolvedTemporalRanking:
    """Resolve only bounded same-metric first-to-latest ranking intents."""
    normalized = _normalized(question)
    increase = bool(
        re.search(
            r"\b(?:(?:largest|biggest|greatest)\s+increase|increased\s+the\s+most)\b", normalized
        )
    )
    decrease = bool(
        re.search(
            r"\b(?:(?:largest|biggest|greatest)\s+decrease|decreased\s+the\s+most)\b", normalized
        )
    )
    absolute = bool(
        re.search(
            r"\b(?:changed\s+(?:the\s+)?most|largest\s+change|biggest\s+change|greatest\s+change)\b",
            normalized,
        )
    )
    matches = [
        intent
        for intent, matched in (
            (AskTemporalRankingIntent.LARGEST_INCREASE, increase),
            (AskTemporalRankingIntent.LARGEST_DECREASE, decrease),
            (AskTemporalRankingIntent.LARGEST_ABSOLUTE_CHANGE, absolute),
        )
        if matched
    ]
    if len(matches) > 1:
        return ResolvedTemporalRanking(intent=None, invalid=True)
    unsupported = bool(
        re.search(r"\b(?:cagr|growth rate|percentage ranking|average annual)\b", normalized)
    )
    if unsupported and re.search(r"\b(?:largest|biggest|greatest|rank|ranking|most)\b", normalized):
        return ResolvedTemporalRanking(intent=None, invalid=True)
    return ResolvedTemporalRanking(intent=matches[0] if matches else None)


def resolve_pattern_metric(
    question: str, series: tuple[NumericTemporalSeries, ...]
) -> ResolvedPatternMetric:
    columns = sorted({item.normalized_column for item in series})
    normalized_question = _normalized(question)
    exact = [
        column
        for column in columns
        if re.search(rf"(?:^| ){re.escape(_normalized(column))}(?: |$)", normalized_question)
    ]
    if len(exact) == 1:
        return ResolvedPatternMetric(metric=exact[0], candidates=tuple(exact))
    if len(exact) > 1:
        return ResolvedPatternMetric(metric=None, invalid=True, candidates=tuple(exact))
    explicit = re.search(r"\b(?:for|in|of)\s+(.+?)\s+across\b", normalized_question)
    if explicit and set(explicit.group(1).split()) - _MATCH_NOISE:
        return ResolvedPatternMetric(metric=None, invalid=True)
    return ResolvedPatternMetric(metric=None)


def _normalized(value: str) -> str:
    return " ".join(_TOKEN.findall(value.casefold()))


def _label_score(question: str, label: str) -> int:
    normalized_label = _normalized(label)
    if not normalized_label:
        return 0
    normalized_question = _normalized(question)
    if re.search(rf"(?:^| ){re.escape(normalized_label)}(?: |$)", normalized_question):
        return 100 + len(normalized_label.split())
    label_tokens = normalized_label.split()
    if set(label_tokens) & {"entity", "metric"} and all(
        len(token) == 1 for token in label_tokens if token not in {"entity", "metric"}
    ):
        return 0
    label_terms = set(label_tokens) - _MATCH_NOISE
    question_terms = set(normalized_question.split()) - _MATCH_NOISE
    return len(label_terms) if label_terms and label_terms <= question_terms else 0


def resolve_numeric_series(
    question: str, series: tuple[NumericTemporalSeries, ...]
) -> ResolvedNumericSeries | None:
    """Resolve one unique M5 row/metric identity without semantic inference."""
    return explain_numeric_series_resolution(question, series).resolved


def explain_numeric_series_resolution(
    question: str, series: tuple[NumericTemporalSeries, ...]
) -> NumericSeriesResolution:
    """Resolve a series identity and report why resolution stopped, for typed planning."""
    if not series:
        return NumericSeriesResolution(outcome="NO_SERIES")
    columns = sorted({item.normalized_column for item in series})
    column_scores = [(value, _label_score(question, value)) for value in columns]
    best_column_score = max((score for _, score in column_scores), default=0)
    best_columns = [value for value, score in column_scores if score == best_column_score and score]
    if not best_columns:
        return NumericSeriesResolution(outcome="NO_COLUMN", column_candidates=tuple(columns))
    if len(best_columns) != 1:
        return NumericSeriesResolution(
            outcome="MULTIPLE_COLUMNS", column_candidates=tuple(best_columns)
        )
    selected_column = best_columns[0]

    normalized_question = _normalized(question)
    normalized_column = _normalized(selected_column)
    residual_question = re.sub(
        rf"(?:^| ){re.escape(normalized_column)}(?: |$)", " ", normalized_question, count=1
    )
    normalized_question_terms = set(residual_question.split())
    residual_terms = normalized_question_terms - _MATCH_NOISE
    rows = sorted(
        {item.normalized_row_key for item in series if item.normalized_column == selected_column}
    )
    row_scores = [(value, _label_score(residual_question, value)) for value in rows]
    best_row_score = max((score for _, score in row_scores), default=0)
    best_rows = [value for value, score in row_scores if score == best_row_score and score]
    if residual_terms:
        if not best_rows:
            return NumericSeriesResolution(
                outcome="ROW_NOT_FOUND",
                column_candidates=(selected_column,),
                row_candidates=tuple(rows),
            )
        if len(best_rows) != 1:
            return NumericSeriesResolution(
                outcome="MULTIPLE_ROWS",
                column_candidates=(selected_column,),
                row_candidates=tuple(best_rows),
            )
        selected_row = best_rows[0]
    elif len(rows) == 1:
        selected_row = rows[0]
    else:
        return NumericSeriesResolution(
            outcome="MULTIPLE_ROWS",
            column_candidates=(selected_column,),
            row_candidates=tuple(rows),
        )

    matching = tuple(
        sorted(
            (
                item
                for item in series
                if item.normalized_row_key == selected_row
                and item.normalized_column == selected_column
            ),
            key=lambda item: (item.points[0].year, item.points[-1].year, item.series_id),
        )
    )
    if not matching:
        return NumericSeriesResolution(
            outcome="ROW_NOT_FOUND", column_candidates=(selected_column,)
        )
    return NumericSeriesResolution(
        outcome="RESOLVED",
        resolved=ResolvedNumericSeries(
            normalized_row_key=selected_row,
            normalized_column=selected_column,
            series=matching,
        ),
        column_candidates=(selected_column,),
        row_candidates=(selected_row,),
    )


def has_numeric_series_overlap(question: str, series: tuple[NumericTemporalSeries, ...]) -> bool:
    return any(
        _label_score(question, item.normalized_row_key)
        or _label_score(question, item.normalized_column)
        for item in series
    )


def _snapshot_text(snapshot: dict[str, Any]) -> str:
    for key in ("text_excerpt", "relevant_excerpt", "raw_value", "caption", "heading"):
        if snapshot.get(key):
            return str(snapshot[key])
    return json.dumps(snapshot, sort_keys=True, default=str)


class AskTemporalAnalyticsService:
    """Project existing M5 numeric segments without creating temporal authority."""

    def __init__(
        self,
        repository_factory: Callable[[Session], _TemporalAskRepository] = ComparisonRepository,
    ) -> None:
        self.repository_factory = repository_factory

    def build(
        self,
        session: Session,
        temporal: FamilyTemporalAnalysis,
        question: str,
        documents: dict[uuid.UUID, Document],
        resolution: ResolvedNumericSeries | None = None,
    ) -> AskTemporalProjectionResult | None:
        resolved = resolution or resolve_numeric_series(question, temporal.lineage.numeric_series)
        if resolved is None:
            return None
        matching = resolved.series
        selected = matching[0]
        repository = self.repository_factory(session)
        item_cache: dict[uuid.UUID, dict[uuid.UUID, ComparisonItem]] = {}
        citations: list[AskCitation] = []
        facts: list[AskDeterministicFact] = []
        segments: list[AskTemporalNumericSegment] = []
        selected_item_ids = {
            authority.comparison_item_id for series in matching for authority in series.authority
        }

        for series in matching:
            points: list[AskTemporalNumericPoint] = []
            for point in series.points:
                items = item_cache.setdefault(
                    point.authority.comparison_id,
                    {
                        item.id: item
                        for item in repository.all_items_with_evidence(
                            point.authority.comparison_id
                        )
                    },
                )
                item = items.get(point.authority.comparison_item_id)
                point_citations = self._point_citations(item, point, series.series_id, documents)
                citations.extend(point_citations)
                facts.append(
                    AskDeterministicFact(
                        fact_id=f"numeric:{series.series_id}:{point.year}",
                        fact_type="NUMERIC_POINT",
                        statement=(
                            f"{point.year} authoritative value is {point.value} ({point.kind})."
                        ),
                        value=point.value,
                        unit="percent" if point.kind == "PERCENT" else None,
                        citation_ids=[citation.citation_id for citation in point_citations],
                    )
                )
                points.append(
                    AskTemporalNumericPoint(
                        document_id=point.document_id,
                        year=point.year,
                        table_id=point.table_id,
                        value=point.value,
                        raw_value=point.raw_value,
                        numeric_kind=point.kind,
                        comparison_id=point.authority.comparison_id,
                        comparison_item_id=point.authority.comparison_item_id,
                        evidence=[
                            AskAnalysisEvidenceReference(
                                evidence_id=citation.evidence_id,
                                side=str((citation.structured_data or {}).get("side", "")),
                                document_id=citation.document_id,
                                page_numbers=citation.page_numbers,
                            )
                            for citation in point_citations
                            if citation.evidence_id is not None and citation.document_id is not None
                        ],
                        citation_ids=[citation.citation_id for citation in point_citations],
                    )
                )
            facts.append(
                AskDeterministicFact(
                    fact_id=f"trend:{series.series_id}",
                    fact_type="NUMERIC_TREND",
                    statement=f"Authoritative trend for this segment is {series.trend}.",
                    value=series.trend,
                )
            )
            segments.append(
                AskTemporalNumericSegment(
                    series_id=series.series_id,
                    normalized_row_key=series.normalized_row_key,
                    normalized_column=series.normalized_column,
                    first_year=points[0].year,
                    last_year=points[-1].year,
                    trend=series.trend,
                    numeric_kind=points[0].numeric_kind,
                    points=points,
                )
            )

        boundaries = [
            AskTemporalBoundary(
                break_type=value.break_type,
                source_year=value.source_year,
                target_year=value.target_year,
                reason=value.reason,
                comparison_id=value.authority.comparison_id if value.authority else None,
                comparison_item_id=value.authority.comparison_item_id if value.authority else None,
                evidence_ids=list(value.authority.evidence_ids) if value.authority else [],
            )
            for value in temporal.lineage.breaks
            if value.break_type == "PLAN_BOUNDARY"
            or (
                value.authority is not None
                and value.authority.comparison_item_id in selected_item_ids
            )
        ]
        scoped_years = [edition.year for edition in temporal.timeline.editions]
        represented = sorted({point.year for segment in segments for point in segment.points})
        missing = [year for year in scoped_years if year not in represented]
        continuity_complete = len(segments) == 1 and not missing and not boundaries
        summary = self._summary(selected, segments, scoped_years, represented, boundaries)
        citation_ids = list(dict.fromkeys(citation.citation_id for citation in citations))
        limitations: list[str] = []
        if not continuity_complete:
            limitations.append(
                "Temporal authority contains independent segments or missing editions; "
                "no continuity is inferred across them."
            )
        if any(not point.citation_ids for segment in segments for point in segment.points):
            limitations.append("Exact evidence is unavailable for one or more temporal points.")
        analysis = AskMultiEditionNumericAnalysis(
            family_key=temporal.family_key,
            entity_label=selected.normalized_row_key,
            metric_label=selected.normalized_column,
            temporal_plan_version=temporal.timeline.temporal_plan_version,
            temporal_plan_fingerprint=temporal.timeline.temporal_plan_fingerprint,
            temporal_lineage_version=temporal.lineage.temporal_lineage_version,
            temporal_lineage_fingerprint=temporal.lineage.temporal_lineage_fingerprint,
            deterministic_summary=summary,
            citation_ids=citation_ids,
            coverage=AskTemporalCoverage(
                editions_in_scope=scoped_years,
                editions_represented=represented,
                missing_editions=missing,
                segment_count=len(segments),
                continuity_complete=continuity_complete,
            ),
            segments=segments,
            boundaries=boundaries,
        )
        return AskTemporalProjectionResult(
            analysis=analysis,
            citations=list({citation.citation_id: citation for citation in citations}.values()),
            facts=facts,
            limitations=limitations,
        )

    def build_pattern(
        self,
        session: Session,
        temporal: FamilyTemporalAnalysis,
        pattern: AskTemporalPattern,
        question: str,
        documents: dict[uuid.UUID, Document],
        *,
        max_rows: int,
    ) -> AskTemporalProjectionResult | None:
        all_series = temporal.lineage.numeric_series
        metric = resolve_pattern_metric(question, all_series)
        if metric.invalid:
            return None
        population = tuple(
            item
            for item in all_series
            if metric.metric is None or item.normalized_column == metric.metric
        )
        grouped: dict[tuple[str, str], list[NumericTemporalSeries]] = {}
        for item in population:
            grouped.setdefault((item.normalized_row_key, item.normalized_column), []).append(item)
        scoped_years = [edition.year for edition in temporal.timeline.editions]
        eligible: list[NumericTemporalSeries] = []
        excluded = 0
        for identity in sorted(grouped):
            segments = grouped[identity]
            if len(segments) != 1 or not self._pattern_segment_complete(
                segments[0], scoped_years, temporal
            ):
                excluded += 1
                continue
            eligible.append(segments[0])
        requested_trend = _PATTERN_TRENDS[pattern]
        matched = sorted(
            (item for item in eligible if item.trend == requested_trend),
            key=lambda item: (
                item.normalized_row_key,
                item.normalized_column,
                item.points[0].year,
                item.series_id,
            ),
        )
        returned = matched[:max_rows]
        matches: list[AskTemporalPatternMatch] = []
        citations: list[AskCitation] = []
        facts: list[AskDeterministicFact] = []
        for item in returned:
            projection = self.build(
                session,
                temporal,
                question,
                documents,
                resolution=ResolvedNumericSeries(
                    normalized_row_key=item.normalized_row_key,
                    normalized_column=item.normalized_column,
                    series=(item,),
                ),
            )
            if projection is None or not isinstance(
                projection.analysis, AskMultiEditionNumericAnalysis
            ):
                continue
            segment = projection.analysis.segments[0]
            matches.append(
                AskTemporalPatternMatch(
                    entity_label=item.normalized_row_key,
                    metric_label=item.normalized_column,
                    trend=item.trend,
                    coverage=projection.analysis.coverage,
                    segment=segment,
                    citation_ids=projection.analysis.citation_ids,
                )
            )
            citations.extend(projection.citations)
            facts.extend(projection.facts)
        citation_ids = list(dict.fromkeys(item.citation_id for item in citations))
        omitted = len(matched) - len(matches)
        limitations = []
        if excluded:
            limitations.append(
                f"{series_phrase(excluded, 'was', 'were')} excluded because deterministic "
                "continuity was unavailable across every scoped edition."
            )
        if omitted:
            limitations.append(
                "The response is bounded to the configured result limit after complete "
                "deterministic pattern evaluation; "
                f"{series_phrase(omitted, 'is', 'are')} omitted from this projection."
            )
        metric_text = f" for {metric.metric}" if metric.metric else ""
        summary = (
            f"CorpusDelta found {len(matched)} complete series{metric_text} that "
            f"{TREND_VERBS[requested_trend]} in every observed edition."
        )
        analysis = AskMultiEditionPatternAnalysis(
            family_key=temporal.family_key,
            requested_pattern=pattern,
            metric_label=metric.metric,
            temporal_plan_version=temporal.timeline.temporal_plan_version,
            temporal_plan_fingerprint=temporal.timeline.temporal_plan_fingerprint,
            temporal_lineage_version=temporal.lineage.temporal_lineage_version,
            temporal_lineage_fingerprint=temporal.lineage.temporal_lineage_fingerprint,
            deterministic_summary=summary,
            citation_ids=citation_ids,
            coverage=AskTemporalPatternCoverage(
                editions_in_scope=scoped_years,
                total_series=len(all_series),
                grouped_identities=len(grouped),
                eligible_continuous_identities=len(eligible),
                matched_identities=len(matched),
                returned_identities=len(matches),
                omitted_identities=omitted,
                truncated=omitted > 0,
                excluded_discontinuous_or_incomplete=excluded,
            ),
            matches=matches,
            limitations=limitations,
        )
        return AskTemporalProjectionResult(
            analysis=analysis,
            citations=list({item.citation_id: item for item in citations}.values()),
            facts=facts,
            limitations=limitations,
        )

    def build_ranking(
        self,
        session: Session,
        temporal: FamilyTemporalAnalysis,
        ranking: AskTemporalRankingIntent,
        question: str,
        documents: dict[uuid.UUID, Document],
        *,
        max_rows: int,
    ) -> AskTemporalProjectionResult | None:
        all_series = temporal.lineage.numeric_series
        metric = resolve_pattern_metric(question, all_series)
        if metric.invalid or metric.metric is None:
            return None
        population = tuple(item for item in all_series if item.normalized_column == metric.metric)
        grouped: dict[tuple[str, str], list[NumericTemporalSeries]] = {}
        for item in population:
            grouped.setdefault((item.normalized_row_key, item.normalized_column), []).append(item)
        scoped_years = [edition.year for edition in temporal.timeline.editions]
        eligible: list[tuple[NumericTemporalSeries, Decimal]] = []
        excluded_continuity = 0
        excluded_numeric = 0
        for identity in sorted(grouped):
            identity_segments = grouped[identity]
            if len(identity_segments) != 1 or not self._pattern_segment_complete(
                identity_segments[0], scoped_years, temporal
            ):
                excluded_continuity += 1
                continue
            segment = identity_segments[0]
            if segment.points[0].kind != segment.points[-1].kind:
                excluded_numeric += 1
                continue
            try:
                first = Decimal(segment.points[0].value)
                latest = Decimal(segment.points[-1].value)
            except InvalidOperation:
                excluded_numeric += 1
                continue
            if not first.is_finite() or not latest.is_finite():
                excluded_numeric += 1
                continue
            eligible.append((segment, latest - first))

        ranked = [
            value
            for value in eligible
            if ranking == AskTemporalRankingIntent.LARGEST_ABSOLUTE_CHANGE
            or (ranking == AskTemporalRankingIntent.LARGEST_INCREASE and value[1] > 0)
            or (ranking == AskTemporalRankingIntent.LARGEST_DECREASE and value[1] < 0)
        ]
        if ranking == AskTemporalRankingIntent.LARGEST_INCREASE:
            ranked.sort(key=lambda value: (-value[1], *self._ranking_tie_key(value[0])))
        elif ranking == AskTemporalRankingIntent.LARGEST_DECREASE:
            ranked.sort(key=lambda value: (value[1], *self._ranking_tie_key(value[0])))
        else:
            ranked.sort(key=lambda value: (-abs(value[1]), *self._ranking_tie_key(value[0])))

        citations: list[AskCitation] = []
        facts: list[AskDeterministicFact] = []
        matches: list[AskTemporalRankingMatch] = []
        for rank, (item, delta) in enumerate(ranked[:max_rows], start=1):
            projection = self.build(
                session,
                temporal,
                question,
                documents,
                resolution=ResolvedNumericSeries(
                    normalized_row_key=item.normalized_row_key,
                    normalized_column=item.normalized_column,
                    series=(item,),
                ),
            )
            if projection is None or not isinstance(
                projection.analysis, AskMultiEditionNumericAnalysis
            ):
                continue
            projected_segment = projection.analysis.segments[0]
            signed_display, absolute_display = self._ranking_displays(
                delta, projected_segment.numeric_kind
            )
            matches.append(
                AskTemporalRankingMatch(
                    rank=rank,
                    entity_label=item.normalized_row_key,
                    metric_label=item.normalized_column,
                    first_year=projected_segment.first_year,
                    latest_year=projected_segment.last_year,
                    first_value=projected_segment.points[0].value,
                    latest_value=projected_segment.points[-1].value,
                    signed_delta=str(delta),
                    signed_delta_display=signed_display,
                    absolute_delta=str(abs(delta)),
                    absolute_delta_display=absolute_display,
                    numeric_kind=projected_segment.numeric_kind,
                    trend=projected_segment.trend,
                    coverage=projection.analysis.coverage,
                    segment=projected_segment,
                    citation_ids=projection.analysis.citation_ids,
                )
            )
            citations.extend(projection.citations)
            facts.extend(projection.facts)
            facts.append(
                AskDeterministicFact(
                    fact_id=f"ranking-change:{item.series_id}",
                    fact_type="TEMPORAL_DERIVED_CHANGE",
                    statement=(
                        f"{item.normalized_row_key} · {item.normalized_column}: "
                        f"{projected_segment.points[0].value} → "
                        f"{projected_segment.points[-1].value} ({signed_display}) from "
                        f"{projected_segment.points[0].year} to "
                        f"{projected_segment.points[-1].year}."
                    ),
                    value=str(delta),
                    unit=(
                        "percentage points" if projected_segment.numeric_kind == "PERCENT" else None
                    ),
                    citation_ids=projection.analysis.citation_ids,
                )
            )
        omitted = len(ranked) - len(matches)
        limitations: list[str] = []
        if excluded_continuity:
            limitations.append(
                f"{series_phrase(excluded_continuity, 'was', 'were')} excluded because "
                "deterministic continuity was unavailable across every scoped edition."
            )
        if excluded_numeric:
            limitations.append(
                f"{series_phrase(excluded_numeric, 'was', 'were')} excluded because comparable "
                "finite first and latest numeric values were unavailable."
            )
        if omitted:
            limitations.append(
                "The response is bounded after complete deterministic ranking; "
                f"{series_phrase(omitted, 'is', 'are')} omitted from this projection."
            )
        summary = (
            f"CorpusDelta ranked {len(ranked)} complete series for {metric.metric} by "
            f"{RANKING_WORDS[ranking]}."
        )
        citation_ids = list(dict.fromkeys(item.citation_id for item in citations))
        analysis = AskMultiEditionChangeRankingAnalysis(
            family_key=temporal.family_key,
            ranking_intent=ranking,
            metric_label=metric.metric,
            temporal_plan_version=temporal.timeline.temporal_plan_version,
            temporal_plan_fingerprint=temporal.timeline.temporal_plan_fingerprint,
            temporal_lineage_version=temporal.lineage.temporal_lineage_version,
            temporal_lineage_fingerprint=temporal.lineage.temporal_lineage_fingerprint,
            deterministic_summary=summary,
            citation_ids=citation_ids,
            coverage=AskTemporalRankingCoverage(
                editions_in_scope=scoped_years,
                total_series=len(all_series),
                grouped_identities=len(grouped),
                eligible_continuous_identities=len(eligible),
                ranked_identities=len(ranked),
                returned_identities=len(matches),
                omitted_identities=omitted,
                truncated=omitted > 0,
                excluded_discontinuous_or_incomplete=excluded_continuity,
                excluded_invalid_numeric=excluded_numeric,
            ),
            matches=matches,
            limitations=limitations,
        )
        return AskTemporalProjectionResult(
            analysis=analysis,
            citations=list({item.citation_id: item for item in citations}.values()),
            facts=facts,
            limitations=limitations,
        )

    @staticmethod
    def _ranking_tie_key(series: NumericTemporalSeries) -> tuple[str, int, str]:
        return series.normalized_row_key, series.points[0].year, series.series_id

    @staticmethod
    def _ranking_displays(delta: Decimal, numeric_kind: str) -> tuple[str, str]:
        if numeric_kind == "PERCENT":
            signed = render_authoritative_numeric_value(
                str(delta), PresentationNumericKind.PERCENTAGE_POINT
            ).display
            absolute = render_authoritative_numeric_value(
                str(abs(delta)), PresentationNumericKind.PERCENTAGE_POINT
            ).display
            return signed, absolute
        signed = f"+{delta}" if delta > 0 else str(delta)
        return signed, str(abs(delta))

    @staticmethod
    def _pattern_segment_complete(
        series: NumericTemporalSeries,
        scoped_years: list[int],
        temporal: FamilyTemporalAnalysis,
    ) -> bool:
        years = [point.year for point in series.points]
        if len(years) != len(set(years)) or sorted(years) != scoped_years:
            return False
        item_ids = {authority.comparison_item_id for authority in series.authority}
        return not any(
            value.break_type == "PLAN_BOUNDARY"
            or (value.authority is not None and value.authority.comparison_item_id in item_ids)
            for value in temporal.lineage.breaks
            if value.source_year in scoped_years and value.target_year in scoped_years
        )

    @staticmethod
    def _point_citations(
        item: ComparisonItem | None,
        point: Any,
        series_id: str,
        documents: dict[uuid.UUID, Document],
    ) -> list[AskCitation]:
        if item is None:
            return []
        allowed_ids = set(point.authority.evidence_ids)
        values: list[AskCitation] = []
        for evidence in sorted(item.evidence, key=lambda value: (value.side, str(value.id))):
            if evidence.id not in allowed_ids or evidence.document_id != point.document_id:
                continue
            document = documents.get(evidence.document_id)
            values.append(
                AskCitation(
                    citation_id=f"m5:{series_id}:{point.year}:{evidence.id}",
                    authority_type="M5_NUMERIC",
                    document_id=evidence.document_id,
                    document_title=document.title if document else None,
                    year=point.year,
                    page_numbers=evidence.page_numbers,
                    excerpt=_snapshot_text(evidence.snapshot)[:1800],
                    table_id=evidence.table_id,
                    comparison_id=item.comparison_id,
                    comparison_item_id=item.id,
                    evidence_id=evidence.id,
                    lineage_id=series_id,
                    numeric_series_id=series_id,
                    structured_data={"side": evidence.side, "locator": evidence.locator},
                )
            )
        return values

    @staticmethod
    def _summary(
        selected: NumericTemporalSeries,
        segments: list[AskTemporalNumericSegment],
        scoped_years: list[int],
        represented: list[int],
        boundaries: list[AskTemporalBoundary],
    ) -> str:
        if len(segments) == 1 and len(represented) == len(scoped_years) and not boundaries:
            return (
                f"{selected.normalized_row_key} · {selected.normalized_column} has "
                f"{len(represented)} authoritative edition values. The trend across these "
                f"editions is {TREND_WORDS[NumericTrend(segments[0].trend)]}."
            )
        return (
            f"{selected.normalized_row_key} · {selected.normalized_column} has "
            f"{len(represented)} authoritative values across {len(segments)} independent "
            "segment(s). Missing or broken continuity remains explicit."
        )
