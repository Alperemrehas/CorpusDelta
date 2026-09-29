import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from corpusdelta.core.config import Settings
from corpusdelta.schemas.ask import (
    AskCitation,
    AskRequest,
    AskResolvedScope,
    AskScope,
    AskScopeMode,
)
from corpusdelta.schemas.ask_plan import (
    AskAuthorityKind,
    AskIntent,
    AskPlanReason,
    AskPlanStatus,
    AskTemporalScopeKind,
)
from corpusdelta.schemas.temporal_lineage import (
    NumericPointKind,
    NumericTemporalPoint,
    NumericTemporalSeries,
    NumericTrend,
    TemporalAuthorityReference,
)
from corpusdelta.services.ask import AskAuthority, AskService
from corpusdelta.services.ask_descriptors import AskEditionDescriptor, AskPlannerCatalog
from corpusdelta.services.ask_planner import AskPlanner, detect_intent_signals


def uid(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"corpusdelta-ask-planner:{name}")


def series(
    entity: str,
    metric: str,
    years: tuple[int, ...] = (2024, 2025, 2026),
    trend: NumericTrend = NumericTrend.INCREASING,
) -> NumericTemporalSeries:
    points = tuple(
        NumericTemporalPoint(
            document_id=uid(f"document:{year}"),
            year=year,
            table_id=uid(f"table:{year}"),
            value=str(10 + index),
            kind=NumericPointKind.NUMBER,
            authority=TemporalAuthorityReference(
                comparison_id=uid(f"comparison:{year}"),
                comparison_item_id=uid(f"item:{entity}:{metric}:{year}"),
            ),
        )
        for index, year in enumerate(years)
    )
    return NumericTemporalSeries(
        series_id=f"series:{entity}:{metric}",
        normalized_row_key=entity.casefold(),
        normalized_column=metric.casefold(),
        points=points,
        trend=trend,
        authority=tuple(point.authority for point in points),
    )


def catalog(
    *,
    years: tuple[int, ...] = (2024, 2025, 2026),
    family_years: tuple[int, ...] | None = None,
    identities: tuple[tuple[str, str], ...] = (
        ("Entity A", "Metric A"),
        ("Entity B", "Metric A"),
        ("Entity A", "Metric B"),
    ),
    ready_pairs: dict[tuple[int, int], uuid.UUID] | None = None,
    mode: AskScopeMode = AskScopeMode.FAMILY,
    family_key: str | None = "annual_reports",
    structured: bool = True,
    lineage: bool = True,
    temporal: bool = True,
    reverse: bool = False,
) -> AskPlannerCatalog:
    editions = tuple(
        AskEditionDescriptor(year=year, document_id=uid(f"document:{year}")) for year in years
    )
    all_series = tuple(series(entity, metric, years) for entity, metric in identities)
    if reverse:
        editions = tuple(reversed(editions))
        all_series = tuple(reversed(all_series))
    if ready_pairs is None:
        ready_pairs = {
            (source, target): uid(f"comparison:{source}:{target}")
            for source, target in zip(years, years[1:], strict=False)
        }
    return AskPlannerCatalog(
        mode=mode,
        family_key=family_key,
        editions=editions,
        family_years=family_years or years,
        ready_pairs=ready_pairs,
        numeric_series=all_series,
        structural_lineage_available=lineage,
        structured_table_available=structured,
        temporal_available=temporal,
    )


def plan(question: str, *, value: AskPlannerCatalog | None = None, years: list[int] | None = None):
    return AskPlanner().plan(question, value or catalog(), scope_years=years or [])


# -- intent precedence ----------------------------------------------------------------


def test_ranking_beats_pairwise_lexical_cues_and_fails_explicit_pair_scope() -> None:
    result = plan("Which metric increased the most from 2025 to 2026?")
    assert result.intent == AskIntent.CHANGE_RANKING
    assert result.authority == AskAuthorityKind.CHANGE_RANKING
    assert result.temporal_scope == AskTemporalScopeKind.EXPLICIT_PAIR
    assert result.status == AskPlanStatus.UNSUPPORTED
    # Scope compatibility is checked before the missing metric: the reason order is contractual.
    assert result.reason == AskPlanReason.UNSUPPORTED_TEMPORAL_SCOPE
    assert result.requested_editions == [2025, 2026]


def test_pattern_beats_generic_temporal_cues() -> None:
    result = plan("Which entities consistently increased across the available editions?")
    assert result.intent == AskIntent.TEMPORAL_PATTERN
    assert result.authority == AskAuthorityKind.PATTERN_ANALYSIS
    assert result.status == AskPlanStatus.READY
    assert result.pattern == "CONSISTENTLY_INCREASING"
    assert result.metric_constraints == []


@pytest.mark.parametrize(
    ("question", "intent", "authority"),
    [
        (
            "Which entities had the largest increase for Metric A across editions?",
            AskIntent.CHANGE_RANKING,
            AskAuthorityKind.CHANGE_RANKING,
        ),
        (
            "What are the values of Metric A for Entity A across editions?",
            AskIntent.NUMERIC_SERIES,
            AskAuthorityKind.NUMERIC_SERIES,
        ),
        (
            "How did Metric A trend across editions for Entity A?",
            AskIntent.NUMERIC_SERIES,
            AskAuthorityKind.NUMERIC_SERIES,
        ),
        (
            "How did the topic evolve from 2024 to 2026?",
            AskIntent.MULTI_EDITION_EVOLUTION,
            AskAuthorityKind.MULTI_EDITION_EVOLUTION,
        ),
        (
            "What changed from 2025 to 2026?",
            AskIntent.PAIRWISE_CHANGE,
            AskAuthorityKind.PAIRWISE_COMPARISON,
        ),
        (
            "Which entities had Metric A increase from 2025 to 2026?",
            AskIntent.PAIRWISE_CHANGE,
            AskAuthorityKind.PAIRWISE_COMPARISON,
        ),
        (
            "Which rows had the largest Metric A result from 2025 to 2026?",
            AskIntent.PAIRWISE_CHANGE,
            AskAuthorityKind.PAIRWISE_COMPARISON,
        ),
        (
            "Who is responsible for the recommendations?",
            AskIntent.STRUCTURED_TABLE_LOOKUP,
            AskAuthorityKind.STRUCTURED_TABLE,
        ),
        (
            "What does the report say about the topic?",
            AskIntent.DOCUMENT_LOOKUP,
            AskAuthorityKind.DOCUMENT_EVIDENCE,
        ),
        (
            "What was the completion rate?",
            AskIntent.DOCUMENT_LOOKUP,
            AskAuthorityKind.DOCUMENT_EVIDENCE,
        ),
    ],
)
def test_intent_precedence_and_authority_mapping(
    question: str, intent: AskIntent, authority: AskAuthorityKind
) -> None:
    result = plan(question)
    assert result.intent == intent
    assert result.authority == authority
    assert result.status == AskPlanStatus.READY


def test_table_cue_without_structured_tables_is_document_lookup() -> None:
    result = plan("Who is responsible for the recommendations?", value=catalog(structured=False))
    assert result.intent == AskIntent.DOCUMENT_LOOKUP
    assert result.status == AskPlanStatus.READY


def test_percentage_and_over_are_not_temporal_cues() -> None:
    result = plan("Which rows increased by over 50%?")
    assert result.intent == AskIntent.PAIRWISE_CHANGE
    assert result.temporal_scope == AskTemporalScopeKind.LATEST_PAIR
    assert result.resolved_editions == [2025, 2026]


# -- temporal resolution and precedence --------------------------------------------------


def test_question_years_precede_scope_years_and_reversed_pair_is_canonical() -> None:
    result = plan("What changed from 2026 to 2025?", years=[2024, 2025])
    assert result.requested_editions == [2025, 2026]
    assert result.resolved_editions == [2025, 2026]
    assert result.temporal_scope == AskTemporalScopeKind.EXPLICIT_PAIR
    assert result.status == AskPlanStatus.READY
    assert result.comparison_id == uid("comparison:2025:2026")


def test_scope_years_apply_when_question_has_no_temporal_expression() -> None:
    result = plan("What changed?", years=[2024, 2025])
    assert result.requested_editions == [2024, 2025]
    assert result.resolved_editions == [2024, 2025]
    assert result.temporal_scope == AskTemporalScopeKind.EXPLICIT_PAIR
    assert result.status == AskPlanStatus.READY

    unavailable = plan("What changed?", years=[2020, 2025])
    assert unavailable.reason == AskPlanReason.EDITION_NOT_AVAILABLE
    assert "selected year 2020" in (unavailable.actionable_message or "")


def test_unavailable_question_year_survives_parsing_and_fails_typed() -> None:
    result = plan("What changed from 2026 to 2031?", years=[2024, 2025])
    assert result.requested_editions == [2026, 2031]
    assert result.reason == AskPlanReason.EDITION_NOT_AVAILABLE
    assert result.status == AskPlanStatus.UNSUPPORTED
    assert "2031" in (result.actionable_message or "")
    assert result.document_ids == []


def test_documents_mode_never_escapes_selected_documents() -> None:
    selected = catalog(years=(2025, 2026), mode=AskScopeMode.DOCUMENTS)
    result = plan("What does the 2024 report say about the topic?", value=selected)
    assert result.reason == AskPlanReason.EDITION_NOT_AVAILABLE
    assert "selected documents" in (result.actionable_message or "")
    assert result.document_ids == []


def test_single_edition_lookup_executes_only_that_edition() -> None:
    result = plan("What does the 2026 report say about the topic?")
    assert result.intent == AskIntent.DOCUMENT_LOOKUP
    assert result.temporal_scope == AskTemporalScopeKind.SINGLE_EDITION
    assert result.resolved_editions == [2026]
    assert result.document_ids == [uid("document:2026")]


def test_latest_pair_default_and_exact_ready_pair_requirement() -> None:
    result = plan("What changed in the topic?")
    assert result.temporal_scope == AskTemporalScopeKind.LATEST_PAIR
    assert result.resolved_editions == [2025, 2026]
    assert result.status == AskPlanStatus.READY
    assert result.comparison_id == uid("comparison:2025:2026")

    missing = plan(
        "What changed in the topic?",
        value=catalog(ready_pairs={(2024, 2025): uid("comparison:2024:2025")}),
    )
    assert missing.intent == AskIntent.PAIRWISE_CHANGE
    assert missing.reason == AskPlanReason.AUTHORITY_NOT_AVAILABLE
    assert missing.status == AskPlanStatus.UNSUPPORTED


def test_relative_editions_resolve_against_boundary() -> None:
    latest = plan("What does the latest edition say about the topic?")
    assert latest.temporal_scope == AskTemporalScopeKind.SINGLE_EDITION
    assert latest.resolved_editions == [2026]

    pair = plan("What changed in the last two editions?")
    assert pair.temporal_scope == AskTemporalScopeKind.LATEST_PAIR
    assert pair.resolved_editions == [2025, 2026]


def test_non_adjacent_pair_executes_only_with_existing_ready_comparison() -> None:
    result = plan("Compare 2024 and 2026.")
    assert result.intent == AskIntent.PAIRWISE_CHANGE
    assert result.reason == AskPlanReason.AUTHORITY_NOT_AVAILABLE

    ready = catalog(ready_pairs={(2024, 2026): uid("comparison:2024:2026")})
    resolved = plan("Compare 2024 and 2026.", value=ready)
    assert resolved.status == AskPlanStatus.READY
    assert resolved.comparison_id == uid("comparison:2024:2026")
    assert resolved.resolved_editions == [2024, 2026]


def test_evolution_range_resolves_every_available_edition() -> None:
    result = plan("How did the topic evolve from 2024 to 2026?")
    assert result.temporal_scope == AskTemporalScopeKind.MULTI_EDITION
    assert result.resolved_editions == [2024, 2025, 2026]
    assert result.status == AskPlanStatus.READY


def test_multi_edition_subset_is_unsupported_in_this_slice() -> None:
    wide = catalog(years=(2023, 2024, 2025, 2026))
    result = plan("How did the topic evolve from 2024 to 2026?", value=wide)
    assert result.intent == AskIntent.MULTI_EDITION_EVOLUTION
    assert result.reason == AskPlanReason.UNSUPPORTED_TEMPORAL_SCOPE


# -- compatibility matrix ------------------------------------------------------------------


def test_single_edition_change_fails_without_becoming_document_lookup() -> None:
    result = plan("What changed in 2026?")
    assert result.intent == AskIntent.PAIRWISE_CHANGE
    assert result.temporal_scope == AskTemporalScopeKind.SINGLE_EDITION
    assert result.reason == AskPlanReason.UNSUPPORTED_TEMPORAL_SCOPE


def test_three_edition_change_language_fails_scope_compatibility() -> None:
    result = plan("Compare 2024, 2025 and 2026.")
    assert result.intent == AskIntent.PAIRWISE_CHANGE
    assert result.reason == AskPlanReason.UNSUPPORTED_TEMPORAL_SCOPE


def test_multi_edition_intents_require_three_editions() -> None:
    two = catalog(years=(2025, 2026))
    pattern = plan("Which entities consistently increased across editions?", value=two)
    assert pattern.intent == AskIntent.TEMPORAL_PATTERN
    assert pattern.reason == AskPlanReason.INSUFFICIENT_EDITIONS

    evolution = plan("How did the topic evolve across editions?", value=two)
    assert evolution.intent == AskIntent.MULTI_EDITION_EVOLUTION
    assert evolution.reason == AskPlanReason.INSUFFICIENT_EDITIONS


def test_pattern_with_explicit_pair_is_unsupported_scope_not_fallback() -> None:
    result = plan("Which entities consistently increased from 2025 to 2026?")
    assert result.intent == AskIntent.TEMPORAL_PATTERN
    assert result.reason == AskPlanReason.UNSUPPORTED_TEMPORAL_SCOPE


def test_temporal_conflict_requires_clarification() -> None:
    result = plan("What changed in 2025 across all editions?")
    assert result.reason == AskPlanReason.AMBIGUOUS_TEMPORAL_SCOPE
    assert result.status == AskPlanStatus.CLARIFICATION_REQUIRED


def test_temporal_intent_without_family_is_typed() -> None:
    result = plan("What changed from 2025 to 2026?", value=catalog(family_key=None, temporal=False))
    assert result.reason == AskPlanReason.FAMILY_NOT_RESOLVED


# -- authority availability --------------------------------------------------------------


def test_evolution_without_structural_lineage_is_typed() -> None:
    result = plan("How did the topic evolve across editions?", value=catalog(lineage=False))
    assert result.reason == AskPlanReason.AUTHORITY_NOT_AVAILABLE


def test_numeric_intents_without_series_are_typed() -> None:
    result = plan("How did Metric A trend across editions?", value=catalog(identities=()))
    assert result.intent == AskIntent.NUMERIC_SERIES
    assert result.reason == AskPlanReason.NO_COMPARABLE_NUMERIC_SERIES


# -- constraints --------------------------------------------------------------------------


def test_numeric_series_resolves_only_uniquely() -> None:
    resolved = plan("What are the values of Metric A for Entity A across editions?")
    assert resolved.status == AskPlanStatus.READY
    assert resolved.metric_constraints == ["metric a"]
    assert resolved.entity_constraints == ["entity a"]

    ambiguous_entity = plan("What are the values of Metric A across editions?")
    assert ambiguous_entity.reason == AskPlanReason.AMBIGUOUS_ENTITY
    assert ambiguous_entity.status == AskPlanStatus.CLARIFICATION_REQUIRED

    unmatched = plan("How did Metric A evolve for Entity C across the available editions?")
    assert unmatched.reason == AskPlanReason.NO_COMPARABLE_NUMERIC_SERIES
    assert "does not establish" in (unmatched.actionable_message or "")


def test_ranking_requires_one_explicit_metric() -> None:
    missing = plan("Which entities had the largest increase across editions?")
    assert missing.reason == AskPlanReason.AMBIGUOUS_METRIC
    assert missing.status == AskPlanStatus.CLARIFICATION_REQUIRED

    ambiguous = plan(
        "Which entities had the largest increase for Metric A and Metric B across editions?"
    )
    assert ambiguous.reason == AskPlanReason.AMBIGUOUS_METRIC

    ranked = plan("Which entities had the largest increase for Metric A across editions?")
    assert ranked.status == AskPlanStatus.READY
    assert ranked.metric_constraints == ["metric a"]
    assert ranked.ranking_intent == "LARGEST_INCREASE"


def test_conflicting_or_unsupported_operators_fail_closed() -> None:
    conflicting = plan(
        "Which entities consistently increased and consistently decreased across editions?"
    )
    assert conflicting.intent == AskIntent.AMBIGUOUS
    assert conflicting.reason == AskPlanReason.UNSUPPORTED_INTENT

    unsupported = plan("Which entities had the largest growth rate ranking across editions?")
    assert unsupported.intent == AskIntent.UNSUPPORTED
    assert unsupported.reason == AskPlanReason.UNSUPPORTED_INTENT


def test_unresolved_reference_requires_clarification() -> None:
    result = plan("What changed in them?")
    assert result.reason == AskPlanReason.UNRESOLVED_REFERENCE
    assert result.status == AskPlanStatus.CLARIFICATION_REQUIRED


def test_planner_is_stable_under_descriptor_retrieval_order() -> None:
    for question in (
        "What are the values of Metric A for Entity A across editions?",
        "What changed from 2025 to 2026?",
        "Which entities had the largest increase for Metric A across editions?",
    ):
        assert (
            plan(question).model_dump() == plan(question, value=catalog(reverse=True)).model_dump()
        )


def test_only_temporal_signals_require_the_temporal_catalog() -> None:
    assert detect_intent_signals("What changed?").needs_temporal_catalog
    assert detect_intent_signals("Compare 2025 and 2026.").needs_temporal_catalog
    assert detect_intent_signals("How did Metric A trend across editions?").needs_temporal_catalog
    assert not detect_intent_signals("What does the report say?").needs_temporal_catalog
    assert not detect_intent_signals(
        "Who is responsible for the recommendations?"
    ).needs_temporal_catalog
    assert not detect_intent_signals("What does the 2026 report say?").needs_temporal_catalog


# -- service orchestration -----------------------------------------------------------------


def _documents(years: tuple[int, ...] = (2024, 2025, 2026)) -> list[SimpleNamespace]:
    return [
        SimpleNamespace(id=uid(f"document:{year}"), year=year, family_key="annual_reports")
        for year in years
    ]


def _session() -> MagicMock:
    session = MagicMock()
    session.scalars.return_value = []
    return session


def _scope(
    documents: list[SimpleNamespace], mode: AskScopeMode = AskScopeMode.FAMILY
) -> AskResolvedScope:
    return AskResolvedScope(
        mode=mode,
        family_key="annual_reports",
        document_ids=[item.id for item in documents],
        years=sorted({item.year for item in documents}),
    )


def _temporal(years: tuple[int, ...] = (2024, 2025, 2026)) -> SimpleNamespace:
    editions = [
        SimpleNamespace(
            document_id=uid(f"document:{year}"), year=year, snapshot_fingerprint="a" * 64
        )
        for year in years
    ]
    pairs = [
        SimpleNamespace(
            source_document_id=source.document_id,
            source_year=source.year,
            target_document_id=target.document_id,
            target_year=target.year,
            comparison_id=uid(f"comparison:{source.year}:{target.year}"),
            comparison_state="READY",
        )
        for source, target in zip(editions, editions[1:], strict=False)
    ]
    return SimpleNamespace(
        timeline=SimpleNamespace(editions=editions, pairs=pairs),
        lineage=SimpleNamespace(
            numeric_series=(series("Entity A", "Metric A", years),), structural_lineages=[object()]
        ),
    )


def test_document_lookup_does_not_build_temporal_catalog_and_executes_one_authority() -> None:
    documents = _documents()
    calls: list[str] = []

    class Service(AskService):
        def _resolve_scope(self, _session, _request):  # type: ignore[no-untyped-def, override]
            return documents, _scope(documents)

        def _temporal(self, _session, _family_key):  # type: ignore[no-untyped-def, override]
            raise AssertionError("document lookup must not build M5 authority")

        def _document_authority(self, _session, _question, selected, authority):  # type: ignore[no-untyped-def, override]
            calls.append("document")
            assert [item.year for item in selected] == [2026]
            authority.citations.append(
                AskCitation(
                    citation_id="evidence:one",
                    authority_type="TEST",
                    document_id=selected[0].id,
                    year=2026,
                    excerpt="Supported evidence.",
                )
            )

        def _synthesize(self, _question, authority):  # type: ignore[no-untyped-def, override]
            calls.append("synthesis")
            return authority

    result = Service(Settings()).answer(
        _session(),
        AskRequest(
            question="What does the 2026 report say about the topic?",
            scope=AskScope(mode=AskScopeMode.FAMILY, family_key="annual_reports"),
        ),
    )
    assert calls == ["document", "synthesis"]
    # Outer scope stays the whole family; execution scope is the plan-resolved edition only.
    assert result.scope.years == [2026]
    assert result.scope.document_ids == [uid("document:2026")]
    assert result.brief is not None
    assert result.plan.status == AskPlanStatus.READY


def test_non_ready_plan_executes_no_authority_analytics_or_model() -> None:
    documents = _documents()

    class Service(AskService):
        def _resolve_scope(self, _session, _request):  # type: ignore[no-untyped-def, override]
            return documents, _scope(documents)

        def _temporal(self, _session, _family_key):  # type: ignore[no-untyped-def, override]
            return _temporal()

        def _document_authority(self, *_args: object) -> None:
            raise AssertionError("non-ready plan must execute no authority")

        def _numeric_authority(self, *_args: object, **_kwargs: object) -> None:
            raise AssertionError("non-ready plan must execute no authority")

        def _pairwise_authority(self, *_args: object, **_kwargs: object) -> None:
            raise AssertionError("non-ready plan must execute no authority")

        def _synthesize(self, *_args: object) -> object:
            raise AssertionError("non-ready plan must execute no synthesis")

    response = Service(Settings()).answer(
        _session(),
        AskRequest(
            question="Which entities had the largest increase across editions?",
            scope=AskScope(mode=AskScopeMode.FAMILY, family_key="annual_reports"),
        ),
    )
    assert response.status == "CLARIFICATION_REQUIRED"
    assert response.plan.reason == AskPlanReason.AMBIGUOUS_METRIC
    assert response.brief.shape == "CLARIFICATION"
    assert response.brief.direct_answer == response.plan.actionable_message
    assert response.analysis is None
    assert response.citations == []


def test_pairwise_executes_with_the_plan_resolved_pair_only() -> None:
    documents = _documents()
    seen: dict[str, object] = {}

    class Service(AskService):
        def _resolve_scope(self, _session, _request):  # type: ignore[no-untyped-def, override]
            return documents, _scope(documents)

        def _temporal(self, _session, _family_key):  # type: ignore[no-untyped-def, override]
            return _temporal()

        def _pairwise_authority(self, _session, _question, **kwargs):  # type: ignore[no-untyped-def, override]
            seen.update(kwargs)
            kwargs["authority"].citations.append(
                AskCitation(
                    citation_id="m4:one",
                    authority_type="M4_EVIDENCE",
                    document_id=uid("document:2025"),
                    year=2025,
                    excerpt="A validated change.",
                    comparison_id=kwargs["comparison_id"],
                )
            )

        def _document_authority(self, *_args: object) -> None:
            raise AssertionError("no fallback to document evidence")

        def _synthesize(self, _question, authority):  # type: ignore[no-untyped-def, override]
            return authority

    result = Service(Settings()).answer(
        _session(),
        AskRequest(
            question="What changed from 2025 to 2026?",
            scope=AskScope(mode=AskScopeMode.FAMILY, family_key="annual_reports"),
        ),
    )
    assert seen["comparison_id"] == uid("comparison:2025:2026")
    assert (seen["source_year"], seen["target_year"]) == (2025, 2026)
    # Removing the initial year filter must not widen execution to the whole family.
    assert result.scope.years == [2025, 2026]
    assert result.scope.document_ids == [uid("document:2025"), uid("document:2026")]


def test_documents_scope_never_escapes_selected_documents_in_service() -> None:
    documents = _documents()[1:]

    class Service(AskService):
        def _resolve_scope(self, _session, _request):  # type: ignore[no-untyped-def, override]
            return documents, _scope(documents, AskScopeMode.DOCUMENTS)

        def _document_authority(self, *_args: object) -> None:
            raise AssertionError("an unavailable document must not be retrieved")

        def _synthesize(self, *_args: object) -> object:
            raise AssertionError("a non-ready plan must not run synthesis")

    response = Service(Settings()).answer(
        _session(),
        AskRequest(
            question="What does the 2024 report say about the topic?",
            scope=AskScope(
                mode=AskScopeMode.DOCUMENTS, document_ids=[item.id for item in documents]
            ),
        ),
    )
    assert response.plan.reason == AskPlanReason.EDITION_NOT_AVAILABLE
    assert response.plan.document_ids == []
    assert response.status == "UNSUPPORTED_REQUEST"


def test_structured_lookup_skips_temporal_catalog_and_executes_only_table_authority() -> None:
    documents = _documents()
    calls: list[str] = []
    session = MagicMock()
    session.scalars.return_value = [["Recommendation", "Who", "By when"]]

    class Service(AskService):
        def _resolve_scope(self, _session, _request):  # type: ignore[no-untyped-def, override]
            return documents, _scope(documents)

        def _temporal(self, _session, _family_key):  # type: ignore[no-untyped-def, override]
            raise AssertionError("structured lookup must not build M5 authority")

        def _table_evidence(self, _session, _question, selected):  # type: ignore[no-untyped-def, override]
            calls.append("structured")
            return [
                AskCitation(
                    citation_id="table:one",
                    authority_type="STRUCTURED_TABLE",
                    document_id=selected[0].id,
                    year=selected[0].year,
                    excerpt="A generic structured row.",
                    structured_data={"Recommendation": "Improve the sample interface."},
                )
            ]

        def _semantic_evidence(self, *_args: object) -> list[AskCitation]:
            raise AssertionError("structured lookup must not run semantic retrieval")

        def _synthesize(self, _question, authority):  # type: ignore[no-untyped-def, override]
            calls.append("synthesis")
            return authority

    response = Service(Settings()).answer(
        session,
        AskRequest(
            question="Who is responsible for the recommendations?",
            scope=AskScope(mode=AskScopeMode.FAMILY, family_key="annual_reports"),
        ),
    )
    assert calls == ["structured", "synthesis"]
    assert response.plan.authority == AskAuthorityKind.STRUCTURED_TABLE
    assert [item.citation_id for item in response.citations] == ["table:one"]


def test_empty_executor_result_sets_typed_execution_reason_without_fallback() -> None:
    documents = _documents()
    session = MagicMock()
    session.scalars.return_value = [["Recommendation", "Who", "By when"]]

    class Service(AskService):
        def _resolve_scope(self, _session, _request):  # type: ignore[no-untyped-def, override]
            return documents, _scope(documents)

        def _table_evidence(self, *_args: object) -> list[AskCitation]:
            return []

        def _semantic_evidence(self, *_args: object) -> list[AskCitation]:
            raise AssertionError("no fallback to semantic evidence")

        def _synthesize(self, *_args: object) -> object:
            raise AssertionError("empty authority must not run synthesis")

    response = Service(Settings()).answer(
        session,
        AskRequest(
            question="Who is responsible for the recommendations?",
            scope=AskScope(mode=AskScopeMode.FAMILY, family_key="annual_reports"),
        ),
    )
    assert response.status == "INSUFFICIENT_AUTHORITY"
    assert response.plan.status == AskPlanStatus.READY
    assert response.plan.execution_reason == AskPlanReason.NO_MATCHING_STRUCTURED_ROWS
    assert "structured table rows" in response.brief.direct_answer
    assert isinstance(response.brief.evidence_ids, list) and response.brief.evidence_ids == []


def test_authority_dataclass_keeps_legacy_defaults() -> None:
    authority = AskAuthority(answer_type="DOCUMENT_EVIDENCE", scope=_scope(_documents()))  # type: ignore[arg-type]
    assert authority.plan is None
    assert authority.brief is None
    assert authority.bounded is False


def test_clarification_candidate_lists_are_bounded() -> None:
    identities = tuple((f"Entity {index:02d}", "Metric A") for index in range(12))
    result = plan(
        "What are the values of Metric A across editions?", value=catalog(identities=identities)
    )
    assert result.reason == AskPlanReason.AMBIGUOUS_ENTITY
    assert "and 4 more" in (result.actionable_message or "")
