import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from corpusdelta.core.config import Settings
from corpusdelta.schemas.ask import (
    AskAnalysisCoverage,
    AskAnswerType,
    AskCitation,
    AskDeterministicFact,
    AskModelOutput,
    AskNumericTableAnalysis,
    AskRequest,
    AskResolvedScope,
    AskScope,
    AskScopeMode,
    AskStatus,
    AskTableProjection,
    AskValidationState,
)
from corpusdelta.services.analysis_llm import AnalysisModelUnavailableError
from corpusdelta.services.ask import (
    AskAuthority,
    AskService,
    AskValidationError,
    route_question,
    validate_ask_output,
)


def scope(*, years: list[int] | None = None) -> AskResolvedScope:
    return AskResolvedScope(
        mode=AskScopeMode.FAMILY,
        family_key="sample_reports",
        document_ids=[uuid.UUID(int=1), uuid.UUID(int=2), uuid.UUID(int=3)],
        years=years or [2024, 2025, 2026],
    )


def citation(
    *,
    citation_id: str = "chunk:one",
    excerpt: str = "Section 3.14 records a deadline of 2027/1/15.",
    document_id: uuid.UUID | None = None,
    year: int = 2024,
    comparison_id: uuid.UUID | None = None,
    lineage_id: str | None = None,
    numeric_series_id: str | None = None,
) -> AskCitation:
    return AskCitation(
        citation_id=citation_id,
        authority_type="TEST",
        document_id=document_id or uuid.UUID(int=1),
        document_title="Generic report",
        year=year,
        page_numbers=[8],
        excerpt=excerpt,
        comparison_id=comparison_id,
        lineage_id=lineage_id,
        numeric_series_id=numeric_series_id,
    )


@pytest.mark.parametrize(
    ("question", "selected", "available", "labels", "expected"),
    [
        (
            "Which recommendations involve the organization?",
            [],
            [2024, 2025, 2026],
            [],
            AskAnswerType.DOCUMENT_EVIDENCE,
        ),
        (
            "What changed from 2025 to 2026?",
            [],
            [2024, 2025, 2026],
            [],
            AskAnswerType.PAIRWISE_CHANGE,
        ),
        (
            "Which entities had Metric A increase from 2025 to 2026?",
            [],
            [2024, 2025, 2026],
            [],
            AskAnswerType.PAIRWISE_CHANGE,
        ),
        (
            "Which rows had the largest Metric A result from 2025 to 2026?",
            [],
            [2024, 2025, 2026],
            [],
            AskAnswerType.PAIRWISE_CHANGE,
        ),
        (
            "Where was Metric A higher while Metric B was lower in 2025 and 2026?",
            [],
            [2024, 2025, 2026],
            [],
            AskAnswerType.PAIRWISE_CHANGE,
        ),
        (
            "How did the topic evolve from 2024 to 2026?",
            [],
            [2024, 2025, 2026],
            [],
            AskAnswerType.TEMPORAL_EVOLUTION,
        ),
        (
            "How did completion rate trend across editions?",
            [],
            [2024, 2025, 2026],
            ["completion rate"],
            AskAnswerType.NUMERIC_TEMPORAL,
        ),
        (
            "Did Entity A Metric A consistently increase across the available editions?",
            [],
            [2024, 2025, 2026],
            ["Entity A Metric A"],
            AskAnswerType.NUMERIC_TEMPORAL,
        ),
        (
            "How did Outcome A evolve for Entity A across the available editions?",
            [],
            [2024, 2025, 2026],
            ["Entity A Outcome A"],
            AskAnswerType.NUMERIC_TEMPORAL,
        ),
        (
            "What was the completion rate?",
            [],
            [2024, 2025, 2026],
            [],
            AskAnswerType.DOCUMENT_EVIDENCE,
        ),
        (
            "Tell me about interoperability.",
            [],
            [2024, 2025, 2026],
            [],
            AskAnswerType.DOCUMENT_EVIDENCE,
        ),
    ],
)
def test_deterministic_router(
    question: str,
    selected: list[int],
    available: list[int],
    labels: list[str],
    expected: AskAnswerType,
) -> None:
    assert (
        route_question(
            question,
            selected_years=selected,
            available_years=available,
            numeric_series_labels=labels,
        )
        == expected
    )


def test_supported_temporal_pattern_precedes_targeted_and_generic_temporal_routes() -> None:
    assert (
        route_question(
            "Which entities consistently increased across the available editions?",
            selected_years=[],
            available_years=[2024, 2025, 2026],
            numeric_series_labels=[],
            temporal_pattern_requested=True,
        )
        == AskAnswerType.NUMERIC_TEMPORAL
    )


def test_supported_temporal_ranking_precedes_pattern_and_targeted_routes() -> None:
    assert (
        route_question(
            "Which entities had the largest increase for Metric A across editions?",
            selected_years=[],
            available_years=[2024, 2025, 2026],
            numeric_series_labels=[],
            temporal_pattern_requested=True,
            temporal_ranking_requested=True,
        )
        == AskAnswerType.NUMERIC_TEMPORAL
    )
    assert (
        route_question(
            "What had the largest increase from 2025 to 2026?",
            selected_years=[],
            available_years=[2024, 2025, 2026],
            numeric_series_labels=[],
            temporal_ranking_requested=True,
        )
        == AskAnswerType.PAIRWISE_CHANGE
    )
    assert (
        route_question(
            "What changed from 2025 to 2026?",
            selected_years=[],
            available_years=[2024, 2025, 2026],
            numeric_series_labels=[],
            temporal_pattern_requested=True,
        )
        == AskAnswerType.PAIRWISE_CHANGE
    )


def test_structured_table_evidence_uses_responsibility_rows() -> None:
    table = SimpleNamespace(
        id=uuid.UUID(int=10),
        headers=["Recommendation", "Who", "By when"],
        structured_data=[
            ["Improve the sample interface.", "Working group", "2027/1/15"],
            ["Unrelated administrative item.", "Secretariat", "2026/2/2"],
        ],
        caption=None,
        page_start=8,
        page_end=8,
    )
    document = SimpleNamespace(id=uuid.UUID(int=1), title="Generic report", year=2026)
    section = SimpleNamespace(title="Interface focus area")
    execution = MagicMock()
    execution.all.return_value = [(table, document, section)]
    session = MagicMock()
    session.execute.return_value = execution

    evidence = AskService(Settings())._table_evidence(
        session,
        "Who is responsible for the interface recommendation and what is due in 2027?",
        [document],
    )

    assert len(evidence) == 1
    assert evidence[0].structured_data == {
        "Recommendation": "Improve the sample interface.",
        "Who": "Working group",
        "By when": "2027/1/15",
    }


def test_validator_rejects_fabricated_and_out_of_scope_citations() -> None:
    authority = AskAuthority(
        answer_type=AskAnswerType.DOCUMENT_EVIDENCE,
        scope=scope(),
        citations=[citation()],
    )
    with pytest.raises(AskValidationError, match="fabricated citation"):
        validate_ask_output(
            AskModelOutput(answer="Unsupported.", citation_ids=["invented"]), authority
        )
    authority.citations = [citation(document_id=uuid.UUID(int=99))]
    with pytest.raises(AskValidationError, match="outside document scope"):
        validate_ask_output(
            AskModelOutput(answer="Supported.", citation_ids=["chunk:one"]), authority
        )


def test_pairwise_and_temporal_authority_are_enforced() -> None:
    pairwise = AskAuthority(
        answer_type=AskAnswerType.PAIRWISE_CHANGE,
        scope=scope(years=[2025, 2026]),
        citations=[citation(year=2025)],
    )
    with pytest.raises(AskValidationError, match="not M4 pairwise authority"):
        validate_ask_output(
            AskModelOutput(answer="The section changed.", citation_ids=["chunk:one"]),
            pairwise,
        )
    temporal = AskAuthority(
        answer_type=AskAnswerType.TEMPORAL_EVOLUTION,
        scope=scope(),
        citations=[citation()],
    )
    with pytest.raises(AskValidationError, match="not M5 temporal authority"):
        validate_ask_output(
            AskModelOutput(answer="The section evolved.", citation_ids=["chunk:one"]),
            temporal,
        )


def test_temporal_continuity_cannot_cross_lineage_boundaries() -> None:
    authority = AskAuthority(
        answer_type=AskAnswerType.TEMPORAL_EVOLUTION,
        scope=scope(),
        citations=[
            citation(citation_id="first", lineage_id="segment-one"),
            citation(citation_id="second", lineage_id="segment-two", year=2026),
        ],
        limitations=["The temporal plan contains an explicit lineage boundary."],
    )
    with pytest.raises(AskValidationError, match="continuity claim"):
        validate_ask_output(
            AskModelOutput(
                answer="The topic had continuous progress throughout the editions.",
                citation_ids=["first", "second"],
            ),
            authority,
        )


def test_temporal_answer_rejects_conflicting_section_for_same_year() -> None:
    authority = AskAuthority(
        answer_type=AskAnswerType.TEMPORAL_EVOLUTION,
        scope=scope(),
        citations=[
            citation(
                excerpt="2025 section 3.5 became 2026 section 3.7.",
                lineage_id="one-lineage",
            )
        ],
    )
    with pytest.raises(AskValidationError, match="conflicting section identifiers"):
        validate_ask_output(
            AskModelOutput(
                answer=(
                    "The 2025 edition used section 3.5. The 2025 edition moved to section 3.7."
                ),
                citation_ids=["chunk:one"],
            ),
            authority,
        )


def test_section_number_and_date_are_allowed_when_cited() -> None:
    authority = AskAuthority(
        answer_type=AskAnswerType.DOCUMENT_EVIDENCE,
        scope=scope(),
        citations=[citation()],
    )
    output = AskModelOutput(
        answer="Section 3.14 gives the 2024 report deadline as 2027/01/15.",
        citation_ids=["chunk:one"],
    )
    assert validate_ask_output(output, authority) == output


def test_unsupported_number_is_rejected() -> None:
    authority = AskAuthority(
        answer_type=AskAnswerType.DOCUMENT_EVIDENCE,
        scope=scope(),
        citations=[citation(excerpt="The recommendation is qualitative.")],
    )
    with pytest.raises(AskValidationError, match="unsupported numeric"):
        validate_ask_output(
            AskModelOutput(answer="There were 19 findings.", citation_ids=["chunk:one"]),
            authority,
        )


def test_internal_citation_alias_is_rejected_from_visible_answer() -> None:
    authority = AskAuthority(
        answer_type=AskAnswerType.DOCUMENT_EVIDENCE,
        scope=scope(),
        citations=[citation()],
    )
    with pytest.raises(AskValidationError, match="internal citation alias"):
        validate_ask_output(
            AskModelOutput(
                answer="The evidence is described by citation-1.",
                citation_ids=["chunk:one"],
            ),
            authority,
        )


def test_bounded_authority_cannot_support_completeness_claim() -> None:
    authority = AskAuthority(
        answer_type=AskAnswerType.DOCUMENT_EVIDENCE,
        scope=scope(),
        citations=[citation(excerpt="One matching recommendation.")],
        limitations=["Structured table evidence was bounded to matching rows."],
    )
    with pytest.raises(AskValidationError, match="claims completeness"):
        validate_ask_output(
            AskModelOutput(
                answer="These are all matching recommendations.",
                citation_ids=["chunk:one"],
            ),
            authority,
        )


def test_numeric_temporal_values_are_strictly_authoritative() -> None:
    authority = AskAuthority(
        answer_type=AskAnswerType.NUMERIC_TEMPORAL,
        scope=scope(),
        citations=[citation(lineage_id="series", numeric_series_id="series")],
        facts=[
            AskDeterministicFact(
                fact_id="point",
                fact_type="NUMERIC_POINT",
                statement="2024 authoritative value is 4.",
                value="4",
            )
        ],
    )
    valid = AskModelOutput(answer="The 2024 value is 4.", citation_ids=["chunk:one"])
    assert validate_ask_output(valid, authority) == valid
    with pytest.raises(AskValidationError, match="unsupported numeric"):
        validate_ask_output(
            AskModelOutput(answer="The 2024 value is 5.", citation_ids=["chunk:one"]),
            authority,
        )


def test_model_unavailable_degrades_to_evidence_only() -> None:
    class UnavailableClient:
        def __enter__(self) -> "UnavailableClient":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def resolve_model(self) -> None:
            raise AnalysisModelUnavailableError("model unavailable")

    authority = AskAuthority(
        answer_type=AskAnswerType.DOCUMENT_EVIDENCE,
        scope=scope(),
        citations=[citation()],
    )
    service = AskService(
        Settings(),
        analysis_client_factory=lambda _settings: UnavailableClient(),  # type: ignore[arg-type]
    )
    response = service._synthesize("What is reported?", authority)
    assert response.status == "EVIDENCE_ONLY"
    assert response.validation.state == AskValidationState.MODEL_UNAVAILABLE
    assert response.supporting_evidence


def test_analytical_projection_survives_model_unavailability() -> None:
    class UnavailableClient:
        def __enter__(self) -> "UnavailableClient":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def resolve_model(self) -> None:
            raise AnalysisModelUnavailableError("model unavailable")

    analysis = AskNumericTableAnalysis(
        comparison_id=uuid.UUID(int=10),
        source_document_id=uuid.UUID(int=1),
        target_document_id=uuid.UUID(int=2),
        source_year=2025,
        target_year=2026,
        selected_table_item_id=uuid.UUID(int=20),
        deterministic_summary="Two rows are in scope.",
        tables=[
            AskTableProjection(
                table_item_id=uuid.UUID(int=20),
                source_table_id=uuid.UUID(int=21),
                target_table_id=uuid.UUID(int=22),
                dimension_labels=["Entity"],
                requested_metrics=["Metric A"],
                available_metrics=[],
                unavailable_metrics=["Metric A"],
                deterministic_summary="Two rows are in scope.",
                coverage=AskAnalysisCoverage(
                    total_rows=2,
                    matched_rows=2,
                    returned_rows=0,
                    omitted_rows=2,
                    truncated=True,
                    authoritative_cells=0,
                    unavailable_cells=2,
                ),
                rows=[],
                key_changes=[],
            )
        ],
    )
    authority = AskAuthority(
        answer_type=AskAnswerType.PAIRWISE_CHANGE,
        scope=scope(years=[2025, 2026]),
        citations=[citation(comparison_id=uuid.UUID(int=10), year=2025)],
        analysis=analysis,
    )

    response = AskService(
        Settings(),
        analysis_client_factory=lambda _settings: UnavailableClient(),  # type: ignore[arg-type]
    )._synthesize("What changed?", authority)

    assert response.status == AskStatus.EVIDENCE_ONLY
    assert response.analysis == analysis


def test_validation_failure_degrades_to_evidence_only() -> None:
    class InvalidClient:
        def __enter__(self) -> "InvalidClient":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def resolve_model(self) -> object:
            return object()

        def chat_structured(self, *_args: object, **_kwargs: object) -> object:
            return SimpleNamespace(
                output=AskModelOutput(answer="Unsupported 19.", citation_ids=["invented"])
            )

    authority = AskAuthority(
        answer_type=AskAnswerType.DOCUMENT_EVIDENCE,
        scope=scope(),
        citations=[citation(excerpt="A qualitative recommendation.")],
    )
    service = AskService(
        Settings(),
        analysis_client_factory=lambda _settings: InvalidClient(),  # type: ignore[arg-type]
    )

    response = service._synthesize("What is reported?", authority)

    assert response.status == AskStatus.EVIDENCE_ONLY
    assert response.validation.state == AskValidationState.VALIDATION_FAILED
    assert response.supporting_evidence == authority.citations


def test_model_uses_short_alias_while_response_preserves_authority_id() -> None:
    class ValidClient:
        def __enter__(self) -> "ValidClient":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def resolve_model(self) -> object:
            return object()

        def chat_structured(self, *_args: object, **_kwargs: object) -> object:
            return SimpleNamespace(
                output=AskModelOutput(
                    answer="The recommendation is qualitative.",
                    citation_ids=["citation-1"],
                )
            )

    original = citation(excerpt="The recommendation is qualitative.")
    authority = AskAuthority(
        answer_type=AskAnswerType.DOCUMENT_EVIDENCE,
        scope=scope(),
        citations=[original],
    )
    response = AskService(
        Settings(),
        analysis_client_factory=lambda _settings: ValidClient(),  # type: ignore[arg-type]
    )._synthesize("What is reported?", authority)

    assert response.status == AskStatus.ANSWERED
    assert response.citations[0].citation_id == original.citation_id


def test_no_authority_returns_insufficient_without_database_writes() -> None:
    document = SimpleNamespace(
        id=uuid.UUID(int=1),
        title="Generic report",
        family_key="sample_reports",
        year=2024,
    )

    class EmptyAuthorityService(AskService):
        def _resolve_scope(
            self, _session: object, _request: AskRequest
        ) -> tuple[list[object], AskResolvedScope]:  # type: ignore[override]
            return [document], scope(years=[2024])

        def _temporal(self, _session: object, _family_key: str) -> None:  # type: ignore[override]
            return None

        def _document_authority(self, *_args: object) -> None:
            return None

    session = MagicMock()
    response = EmptyAuthorityService(Settings()).answer(
        session,
        AskRequest(
            question="What is reported?",
            scope=AskScope(mode=AskScopeMode.FAMILY, family_key="sample_reports"),
        ),
    )

    assert response.status == AskStatus.INSUFFICIENT_AUTHORITY
    assert response.supporting_evidence == []
    session.commit.assert_not_called()
    session.flush.assert_not_called()
