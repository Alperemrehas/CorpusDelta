import uuid
from decimal import Decimal

from corpusdelta.models.document import DocumentSection, DocumentTable
from corpusdelta.services.temporal import (
    align_sections,
    canonical_headers,
    discover_row_key,
    numeric_delta,
    numeric_headers,
    semantic_heading,
    structural_heading,
)


def section(ordinal: int, title: str, *, level: int = 1) -> DocumentSection:
    return DocumentSection(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        ordinal=ordinal,
        title=title,
        level=level,
        text="",
        provenance=[],
    )


def test_heading_normalization_preserves_structural_numbering() -> None:
    assert structural_heading(" 3.1  Sample—Section ") == "3.1 sample-section"
    assert semantic_heading("3.1 Sample Section") == "sample section"
    assert semantic_heading("Annual Report 2025 Results") == "annual report <year> results"


def test_numeric_headers_keep_periods_separate_from_structural_alignment() -> None:
    table = DocumentTable(
        headers=[
            "2022",
            "FY2023",
            "FY 2024",
            "Year ended December 31, 2024",
            "3. Revenue",
            None,
        ]
    )
    assert numeric_headers(table) == [
        "2022",
        "2023",
        "2024",
        "year ended december 31, 2024",
        "revenue",
        "column_5",
    ]
    assert numeric_headers(DocumentTable(headers=[" FY2022 ", "2023"])) == ["2022", "2023"]
    assert canonical_headers(DocumentTable(headers=["2022", "2023"])) == ["<year>", "<year>"]


def test_alignment_is_one_to_one_and_detects_added_removed() -> None:
    source = [
        section(0, "Source", level=0),
        section(1, "3.1 Sample Section"),
        section(2, "Old"),
    ]
    target = [
        section(0, "Target", level=0),
        section(1, "3.2 Sample Section"),
        section(2, "New"),
    ]
    matches = align_sections(
        source,
        target,
        fuzzy_threshold=0.9,
        ambiguity_margin=0.05,
    )
    matched = [item for item in matches if item.source and item.target]
    assert len({item.source.section.id for item in matched}) == len(matched)
    assert any(item.method == "NORMALIZED_HEADING" for item in matches)
    assert any(item.change_type == "REMOVED" for item in matches)
    assert any(item.change_type == "ADDED" for item in matches)


def test_numeric_delta_distinguishes_percentage_points_and_zero() -> None:
    changed = numeric_delta("20%", "25%")
    assert changed["absolute_delta"] == "5"
    assert changed["relative_percentage_change"] == "25.00"
    assert changed["percentage_point_delta"] == "5"
    zero = numeric_delta("0", "10")
    assert zero["relative_percentage_change"] is None
    assert zero["reason"] == "BASELINE_ZERO"


def test_numeric_looking_identifier_is_eligible_as_row_key() -> None:
    source = [["001", 10], ["002", 20], ["003", 30]]
    target = [["001", 11], ["002", 20], ["003", 31]]
    assert discover_row_key(source, target, [(0, 0), (1, 1)]) == (0, 0)


def test_non_numeric_values_remain_non_comparable() -> None:
    result = numeric_delta("pending", "complete")
    assert result["comparable"] is False
    assert Decimal("1.0") == Decimal("1.00")
