import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from corpusdelta.core.config import Settings
from corpusdelta.models.comparison import Comparison, ComparisonEvidence, ComparisonItem
from corpusdelta.models.document import DocumentTable
from corpusdelta.schemas.ask import (
    AskAnalyticalRow,
    AskAnswerType,
    AskMetricCell,
    AskMetricCellState,
    AskResolvedScope,
    AskScopeMode,
)
from corpusdelta.schemas.ask_plan import (
    AskAuthorityKind,
    AskIntent,
    AskPlan,
    AskPlanStatus,
    AskTemporalScopeKind,
)
from corpusdelta.services.ask import AskAuthority, AskService
from corpusdelta.services.ask_analytics import (
    AskAnalyticsService,
    _parse_predicate_groups,
    _requested_metrics,
    _requested_phrases,
)
from corpusdelta.services.ask_answer_composer import AskAnswerComposer


def predicate_row(
    *,
    metric_a: tuple[AskMetricCellState, str | None],
    metric_b: tuple[AskMetricCellState, str | None],
    metric_c: tuple[AskMetricCellState, str | None],
) -> AskAnalyticalRow:
    return AskAnalyticalRow(
        normalized_key="entity-a",
        display_label="Entity A",
        metrics=[
            AskMetricCell(
                fact_id=f"metric-{index}",
                state=state,
                normalized_row_key="entity-a",
                metric=metric,
                absolute_delta=delta,
            )
            for index, (metric, (state, delta)) in enumerate(
                [
                    ("Metric A", metric_a),
                    ("Metric B", metric_b),
                    ("Metric C", metric_c),
                ]
            )
        ],
    )


def evidence(
    item_id: uuid.UUID, side: str, document_id: uuid.UUID, value: str
) -> ComparisonEvidence:
    return ComparisonEvidence(
        id=uuid.uuid4(),
        comparison_item_id=item_id,
        side=side,
        document_id=document_id,
        page_numbers=[4 if side == "SOURCE" else 6],
        doc_item_refs=[],
        locator={},
        snapshot={"raw_value": value},
    )


def numeric_item(
    comparison_id: uuid.UUID,
    table_item_id: uuid.UUID,
    source_document_id: uuid.UUID,
    target_document_id: uuid.UUID,
    *,
    ordinal: int,
    row: str,
    metric: str,
    source: str,
    target: str,
    delta: str,
    relative: str,
) -> ComparisonItem:
    item = ComparisonItem(
        id=uuid.uuid4(),
        comparison_id=comparison_id,
        parent_item_id=table_item_id,
        item_key=f"numeric:{row}:{metric}",
        item_type="NUMERIC",
        source_table_id=uuid.UUID(int=10),
        target_table_id=uuid.UUID(int=11),
        alignment_method="ROW_COLUMN_KEY",
        alignment_score=1,
        change_type="MODIFIED",
        ordinal=ordinal,
        result={
            "row_key": row,
            "column": metric,
            "source_raw": source,
            "target_raw": target,
            "source_value": source,
            "target_value": target,
            "absolute_delta": delta,
            "relative_percentage_change": relative,
            "percentage_point_delta": None,
        },
    )
    item.evidence = [
        evidence(item.id, "SOURCE", source_document_id, source),
        evidence(item.id, "TARGET", target_document_id, target),
    ]
    return item


def projection(*, row_limit: int = 250, question: str | None = None):
    comparison_id = uuid.uuid4()
    source_document_id = uuid.UUID(int=1)
    target_document_id = uuid.UUID(int=2)
    comparison = Comparison(
        id=comparison_id,
        source_document_id=source_document_id,
        target_document_id=target_document_id,
        status="READY",
        algorithm_version=1,
        comparison_config_fingerprint="a" * 64,
        source_snapshot_fingerprint="b" * 64,
        target_snapshot_fingerprint="c" * 64,
    )
    table_item = ComparisonItem(
        id=uuid.uuid4(),
        comparison_id=comparison_id,
        item_key="table:one",
        item_type="TABLE",
        source_table_id=uuid.UUID(int=10),
        target_table_id=uuid.UUID(int=11),
        alignment_method="EXACT_HEADERS",
        alignment_score=1,
        change_type="MODIFIED",
        ordinal=1,
        result={
            "source_headers": ["region", "revenue", "cost", "incidents"],
            "target_headers": ["region", "revenue", "cost", "incidents"],
            "row_key_columns": [0, 0],
        },
    )
    table_item.evidence = [
        evidence(table_item.id, "SOURCE", source_document_id, "source table"),
        evidence(table_item.id, "TARGET", target_document_id, "target table"),
    ]
    numeric = [
        numeric_item(
            comparison_id,
            table_item.id,
            source_document_id,
            target_document_id,
            ordinal=2,
            row="north",
            metric="revenue",
            source="10",
            target="15",
            delta="5",
            relative="50",
        ),
        numeric_item(
            comparison_id,
            table_item.id,
            source_document_id,
            target_document_id,
            ordinal=3,
            row="south",
            metric="revenue",
            source="20",
            target="10",
            delta="-10",
            relative="-50",
        ),
    ]
    source_table = DocumentTable(
        id=uuid.UUID(int=10),
        document_id=source_document_id,
        ordinal=1,
        headers=["Region", "Revenue", "Cost", "Incidents"],
        structured_data=[["North", "10", "", "5"], ["South", "20", "", "5"]],
        markdown="",
    )
    target_table = DocumentTable(
        id=uuid.UUID(int=11),
        document_id=target_document_id,
        ordinal=1,
        headers=["Region", "Revenue", "Cost", "Incidents"],
        structured_data=[["North", "15", "", "5"], ["South", "10", "", "5"]],
        markdown="",
    )
    session = MagicMock()
    session.get.side_effect = lambda _model, identifier: {
        source_table.id: source_table,
        target_table.id: target_table,
    }.get(identifier)
    settings = Settings(ask_max_analysis_rows=row_limit)
    documents = {
        source_document_id: SimpleNamespace(title="Source report", year=2025),
        target_document_id: SimpleNamespace(title="Target report", year=2026),
    }
    result = AskAnalyticsService(settings).project(
        session,
        question=question
        or (
            "How did outcomes by region change from 2025 to 2026? "
            "Compare Revenue, Cost, and Incidents."
        ),
        comparison=comparison,
        items=[table_item, *numeric],
        documents=documents,  # type: ignore[arg-type]
        source_year=2025,
        target_year=2026,
    )
    assert result is not None
    return result


def test_generic_projection_keeps_population_metrics_and_fact_identity() -> None:
    result = projection()
    table = result.analysis.tables[0]

    assert table.dimension_labels == ["region"]
    assert table.requested_metrics == ["revenue", "cost", "incidents"]
    assert table.available_metrics == ["revenue"]
    assert table.unavailable_metrics == ["cost", "incidents"]
    assert [row.normalized_key for row in table.rows] == ["north", "south"]
    north_revenue, north_cost, north_incidents = table.rows[0].metrics
    assert north_revenue.state == AskMetricCellState.AUTHORITATIVE_CHANGE
    assert north_revenue.source_value == "10"
    assert north_revenue.target_value == "15"
    assert north_revenue.absolute_delta_display == "+5"
    assert north_revenue.relative_percentage_change_display == "50.00%"
    assert north_cost.state == AskMetricCellState.BLANK_SOURCE
    assert north_cost.absolute_delta is None
    assert north_incidents.state == AskMetricCellState.NO_M4_NUMERIC_ITEM
    assert north_incidents.source_raw == "5"
    assert north_incidents.target_raw == "5"
    assert north_incidents.absolute_delta is None
    assert "North · revenue" in result.facts[0].statement


def test_projection_deduplicates_evidence_and_ranks_within_metric() -> None:
    result = projection()
    table = result.analysis.tables[0]

    evidence_ids = [citation.evidence_id for citation in result.citations]
    assert len(evidence_ids) == len(set(evidence_ids))
    assert [change.normalized_row_key for change in table.key_changes] == ["south", "north"]
    assert table.coverage.increase_counts == {"revenue": 1}
    assert table.coverage.decrease_counts == {"revenue": 1}
    assert all(change.metric == "revenue" for change in table.key_changes)
    assert table.key_changes[0].source_value == "20"
    assert table.key_changes[0].target_value == "10"
    assert table.key_changes[0].direction == "DECREASED"


def test_response_bound_applies_after_complete_population_analysis() -> None:
    result = projection(row_limit=1)
    coverage = result.analysis.tables[0].coverage

    assert coverage.total_rows == 2
    assert coverage.returned_rows == 1
    assert coverage.omitted_rows == 1
    assert coverage.truncated is True


def test_row_scoped_question_keeps_only_exact_dimension_row() -> None:
    result = projection(
        question=(
            "How did North outcomes change from 2025 to 2026? Compare Revenue, Cost, and Incidents."
        )
    )
    table = result.analysis.tables[0]
    assert [row.normalized_key for row in table.rows] == ["north"]


def test_increased_and_decreased_predicates_use_only_authoritative_deltas() -> None:
    increased = projection(question="Which regions had Revenue increased from 2025 to 2026?")
    decreased = projection(question="Which regions had Revenue decreased from 2025 to 2026?")

    assert [row.normalized_key for row in increased.analysis.tables[0].rows] == ["north"]
    assert [row.normalized_key for row in decreased.analysis.tables[0].rows] == ["south"]


def test_shared_suffix_or_predicate_preserves_and_or_structure() -> None:
    parsed = _parse_predicate_groups(
        "Metric A increased while either Metric B or Metric C increased.",
        ["Metric A", "Metric B", "Metric C"],
    )

    assert parsed.intent is True
    assert parsed.supported is True
    assert [
        [(predicate.metric, predicate.operator) for predicate in group.alternatives]
        for group in parsed.groups
    ] == [
        [("Metric A", "INCREASED")],
        [("Metric B", "INCREASED"), ("Metric C", "INCREASED")],
    ]


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (
            "Metric A increased while Metric B increased.",
            [[("Metric A", "INCREASED")], [("Metric B", "INCREASED")]],
        ),
        (
            "higher Metric A while higher Metric B.",
            [[("Metric A", "INCREASED")], [("Metric B", "INCREASED")]],
        ),
        (
            "higher Metric A but also higher Metric B or Metric C.",
            [
                [("Metric A", "INCREASED")],
                [("Metric B", "INCREASED"), ("Metric C", "INCREASED")],
            ],
        ),
        (
            "lower Metric A while lower Metric B or Metric C.",
            [
                [("Metric A", "DECREASED")],
                [("Metric B", "DECREASED"), ("Metric C", "DECREASED")],
            ],
        ),
    ],
)
def test_leading_and_trailing_directions_compile_to_bounded_groups(
    question: str, expected: list[list[tuple[str, str]]]
) -> None:
    parsed = _parse_predicate_groups(question, ["Metric A", "Metric B", "Metric C"])

    assert parsed.intent is True
    assert parsed.supported is True
    assert [
        [(predicate.metric, predicate.operator) for predicate in group.alternatives]
        for group in parsed.groups
    ] == expected


def test_shared_leading_or_predicate_preserves_missing_authority_semantics() -> None:
    parsed = _parse_predicate_groups(
        "higher Metric A but also higher Metric B or Metric C.",
        ["Metric A", "Metric B", "Metric C"],
    )
    service = AskAnalyticsService(Settings())
    missing_alternatives = predicate_row(
        metric_a=(AskMetricCellState.AUTHORITATIVE_CHANGE, "5"),
        metric_b=(AskMetricCellState.BLANK_SOURCE, None),
        metric_c=(AskMetricCellState.METRIC_NOT_AVAILABLE, None),
    )
    second_matches = predicate_row(
        metric_a=(AskMetricCellState.AUTHORITATIVE_CHANGE, "5"),
        metric_b=(AskMetricCellState.AUTHORITATIVE_CHANGE, "2"),
        metric_c=(AskMetricCellState.NO_M4_NUMERIC_ITEM, None),
    )
    third_matches = predicate_row(
        metric_a=(AskMetricCellState.AUTHORITATIVE_CHANGE, "5"),
        metric_b=(AskMetricCellState.MISSING_ROW, None),
        metric_c=(AskMetricCellState.AUTHORITATIVE_CHANGE, "1"),
    )

    assert service._matches_predicates(missing_alternatives, parsed.groups) is False
    assert service._matches_predicates(second_matches, parsed.groups) is True
    assert service._matches_predicates(third_matches, parsed.groups) is True


def test_no_predicate_intent_remains_a_broad_comparison() -> None:
    parsed = _parse_predicate_groups(
        "Compare Metric A, Metric B, and Metric C.",
        ["Metric A", "Metric B", "Metric C"],
    )

    assert parsed.intent is False
    assert parsed.supported is True
    assert parsed.groups == []


def test_shared_suffix_predicate_requires_authority_in_each_and_group() -> None:
    parsed = _parse_predicate_groups(
        "Metric A increased while either Metric B or Metric C increased.",
        ["Metric A", "Metric B", "Metric C"],
    )
    service = AskAnalyticsService(Settings())
    first_only = predicate_row(
        metric_a=(AskMetricCellState.AUTHORITATIVE_CHANGE, "5"),
        metric_b=(AskMetricCellState.BLANK_SOURCE, None),
        metric_c=(AskMetricCellState.METRIC_NOT_AVAILABLE, None),
    )
    second_matches = predicate_row(
        metric_a=(AskMetricCellState.AUTHORITATIVE_CHANGE, "5"),
        metric_b=(AskMetricCellState.AUTHORITATIVE_CHANGE, "2"),
        metric_c=(AskMetricCellState.NO_M4_NUMERIC_ITEM, None),
    )
    third_matches = predicate_row(
        metric_a=(AskMetricCellState.AUTHORITATIVE_CHANGE, "5"),
        metric_b=(AskMetricCellState.MISSING_ROW, None),
        metric_c=(AskMetricCellState.AUTHORITATIVE_CHANGE, "1"),
    )
    first_missing = predicate_row(
        metric_a=(AskMetricCellState.BLANK_TARGET, None),
        metric_b=(AskMetricCellState.AUTHORITATIVE_CHANGE, "2"),
        metric_c=(AskMetricCellState.AUTHORITATIVE_CHANGE, "1"),
    )

    assert service._matches_predicates(first_only, parsed.groups) is False
    assert service._matches_predicates(second_matches, parsed.groups) is True
    assert service._matches_predicates(third_matches, parsed.groups) is True
    assert service._matches_predicates(first_missing, parsed.groups) is False


def test_incomplete_or_negated_predicate_fails_closed() -> None:
    incomplete = _parse_predicate_groups(
        "Metric A increased while Metric B changed.",
        ["Metric A", "Metric B"],
    )
    negated = _parse_predicate_groups(
        "Metric A did not increase while Metric B increased.",
        ["Metric A", "Metric B"],
    )

    assert incomplete.intent is True and incomplete.supported is False
    assert incomplete.groups == []
    assert negated.intent is True and negated.supported is False
    assert negated.groups == []


def test_incomplete_predicate_does_not_return_unfiltered_population() -> None:
    result = projection(question="Revenue increased while Cost changed from 2025 to 2026.")
    table = result.analysis.tables[0]

    assert table.coverage.total_rows == 2
    assert table.coverage.matched_rows == 0
    assert table.rows == []
    assert table.key_changes == []


def test_and_or_predicates_fail_closed_for_unavailable_metrics() -> None:
    strict = projection(
        question=("Which regions had Revenue increased and Cost increased from 2025 to 2026?")
    )
    mixed = projection(
        question=(
            "Which regions had Revenue increased and either Cost increased or "
            "Incidents increased from 2025 to 2026?"
        )
    )

    assert strict.analysis.tables[0].rows == []
    assert mixed.analysis.tables[0].rows == []
    assert strict.analysis.tables[0].coverage.total_rows == 2
    assert strict.analysis.tables[0].coverage.matched_rows == 0


def test_predicate_filtering_precedes_response_bound() -> None:
    result = projection(
        row_limit=1,
        question="Which regions had Revenue decreased from 2025 to 2026?",
    )
    coverage = result.analysis.tables[0].coverage

    assert coverage.total_rows == 2
    assert coverage.matched_rows == 1
    assert coverage.returned_rows == 1
    assert coverage.truncated is False


def test_brief_model_packet_excludes_full_m4_results_and_preserves_ui_rows() -> None:
    result = projection()
    analysis = result.analysis
    table = analysis.tables[0]
    aliases = {
        citation.citation_id: f"citation-{index}"
        for index, citation in enumerate(result.citations, start=1)
    }
    model_citations = [
        citation.model_copy(
            update={
                "citation_id": aliases[citation.citation_id],
                "excerpt": citation.excerpt[:240],
                "structured_data": {"side": citation.structured_data["side"]},
            }
        )
        for citation in result.citations
    ]
    plan = AskPlan(
        intent=AskIntent.PAIRWISE_CHANGE,
        intent_label="Change between two editions",
        authority=AskAuthorityKind.PAIRWISE_COMPARISON,
        authority_label="Deterministic edition comparison",
        temporal_scope=AskTemporalScopeKind.EXPLICIT_PAIR,
        temporal_scope_label="Two named editions",
        resolved_editions=[2025, 2026],
        status=AskPlanStatus.READY,
    )
    authority = AskAuthority(
        answer_type=AskAnswerType.PAIRWISE_CHANGE,
        scope=AskResolvedScope(
            mode=AskScopeMode.FAMILY,
            family_key="annual_reports",
            document_ids=[uuid.UUID(int=1), uuid.UUID(int=2)],
            years=[2025, 2026],
        ),
        citations=result.citations,
        facts=result.facts,
        analysis=analysis,
        plan=plan,
    )
    authority.brief = AskAnswerComposer().compose(plan, authority)

    packet = AskService(Settings())._brief_model_packet(
        "How did results by region change from 2025 to 2026? Compare Revenue.",
        authority,
        model_citations,
        result.facts,
        aliases,
    )

    assert set(packet) == {"question", "brief", "citations", "facts", "instructions"}
    assert "rows" not in packet["brief"] and "tables" not in packet["brief"]
    assert len(table.rows) == 2
    assert packet["brief"]["direct_answer"] == table.deterministic_summary
    assert all(citation["citation_id"].startswith("citation-") for citation in packet["citations"])
    assert all(
        value.startswith("citation-")
        for finding in packet["brief"]["key_findings"]
        for value in finding["citation_ids"]
    )
    assert all("result" not in citation for citation in packet["citations"])


def test_blank_metric_is_not_converted_to_zero() -> None:
    result = projection()
    blank = result.analysis.tables[0].rows[0].metrics[1]
    unchanged_without_item = result.analysis.tables[0].rows[0].metrics[2]
    assert blank.state == AskMetricCellState.BLANK_SOURCE
    assert blank.source_value is None
    assert blank.target_value is None
    assert blank.absolute_delta is None
    assert unchanged_without_item.state == AskMetricCellState.NO_M4_NUMERIC_ITEM
    assert unchanged_without_item.source_raw == "5"
    assert unchanged_without_item.target_raw == "5"
    assert unchanged_without_item.source_value is None
    assert unchanged_without_item.target_value is None
    assert unchanged_without_item.absolute_delta is None


def test_requested_metric_prefers_exact_header_over_longer_header() -> None:
    assert _requested_metrics(
        "Compare Success and Limited Success.", ["success", "limited success"]
    ) == ["success", "limited success"]


def test_requested_metrics_exclude_following_instruction_clause() -> None:
    assert _requested_phrases(
        "Compare Revenue, Cost, and Incidents, and explain the exact reported values."
    ) == ["revenue", "cost", "incidents"]
