import pytest

from corpusdelta.services.ask_temporal_parsing import (
    RelativeEdition,
    TemporalForm,
    parse_temporal_candidates,
    parse_year_candidates,
)


@pytest.mark.parametrize(
    ("question", "years", "form"),
    [
        ("What changed from 2025 to 2026?", (2025, 2026), TemporalForm.RANGE),
        ("What changed from 2026 to 2025?", (2025, 2026), TemporalForm.RANGE),
        ("What changed between 2024 and 2026?", (2024, 2026), TemporalForm.RANGE),
        ("Compare Metric A 2024-2026.", (2024, 2026), TemporalForm.RANGE),
        ("Compare 2025 and 2026.", (2025, 2026), TemporalForm.YEARS),
        ("Compare 2025 vs 2026 for Metric A.", (2025, 2026), TemporalForm.YEARS),
        ("What does the 2026 report say?", (2026,), TemporalForm.YEARS),
    ],
)
def test_bounded_year_syntax_is_detected(
    question: str, years: tuple[int, ...], form: TemporalForm
) -> None:
    candidates = parse_temporal_candidates(question)
    assert candidates.years == years
    assert candidates.form == form
    assert candidates.conflict is False


@pytest.mark.parametrize(
    "question",
    [
        "What does section 3.2024 say about Metric A?",
        "What is on page 2025 of the report?",
        "Which rows show 2024% for Metric A?",
        "Which budget line was $2025?",
        "Which value equals 2,025 units?",
        "Which entries are dated 2024-01?",
        "What does table 2026 contain?",
        "Which items reference figure 2025?",
    ],
)
def test_structural_and_numeric_contexts_are_not_editions(question: str) -> None:
    assert parse_year_candidates(question) == ()
    assert parse_temporal_candidates(question).form == TemporalForm.NONE


def test_unavailable_year_survives_parsing_unchanged() -> None:
    assert parse_year_candidates("What changed from 2026 to 2031?") == (2026, 2031)


@pytest.mark.parametrize(
    ("question", "relative"),
    [
        ("What does the latest edition say?", RelativeEdition.LATEST),
        ("What did the previous report record?", RelativeEdition.PREVIOUS),
        ("What changed in the last two editions?", RelativeEdition.LATEST_PAIR),
        ("What changed between the latest and previous edition?", RelativeEdition.LATEST_PAIR),
    ],
)
def test_relative_editions_are_detected(question: str, relative: RelativeEdition) -> None:
    candidates = parse_temporal_candidates(question)
    assert candidates.form == TemporalForm.RELATIVE
    assert candidates.relative == relative
    assert candidates.years == ()


@pytest.mark.parametrize(
    "question",
    [
        "How did Metric A trend across editions?",
        "How did the topic evolve over time?",
        "Show Metric A across all available editions.",
        "What is the trajectory of Metric A?",
    ],
)
def test_multi_edition_language_is_detected(question: str) -> None:
    candidates = parse_temporal_candidates(question)
    assert candidates.multi is True
    assert candidates.form == TemporalForm.MULTI


def test_multi_language_with_explicit_range_keeps_range_bounds() -> None:
    candidates = parse_temporal_candidates("How did the topic evolve from 2024 to 2026?")
    assert candidates.form == TemporalForm.RANGE
    assert candidates.multi is True
    assert candidates.conflict is False


@pytest.mark.parametrize(
    "question",
    [
        "What changed in 2025 across all editions?",
        "What changed in the latest edition compared with 2024?",
        "How did Metric A change since 2024?",
        "What was Metric A until 2025?",
    ],
)
def test_conflicting_or_open_ended_temporal_expressions_are_flagged(question: str) -> None:
    assert parse_temporal_candidates(question).conflict is True


def test_bare_numbers_and_percentages_are_not_temporal() -> None:
    candidates = parse_temporal_candidates("Which rows increased by more than 50%?")
    assert candidates.form == TemporalForm.NONE
    assert candidates.multi is False
