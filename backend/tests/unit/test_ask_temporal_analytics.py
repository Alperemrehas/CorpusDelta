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
