import uuid
from collections.abc import Sequence

import pytest

from corpusdelta.core.config import Settings
from corpusdelta.models.comparison import ComparisonEvidence, ComparisonItem
from corpusdelta.services.analysis_packets import (
    AnalysisPacketBuilder,
    AnalysisPacketConstructionError,
)


def stable_uuid(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"corpusdelta-test:{name}")


def settings(**updates: object) -> Settings:
    return Settings().model_copy(update=updates)


def evidence(
    item_id: uuid.UUID,
    name: str,
    side: str,
    *,
    section_id: uuid.UUID | None = None,
    table_id: uuid.UUID | None = None,
    snapshot: dict[str, object] | None = None,
) -> ComparisonEvidence:
    return ComparisonEvidence(
        id=stable_uuid(f"evidence:{name}:{side}"),
        comparison_item_id=item_id,
        side=side,
        document_id=stable_uuid(f"document:{side}"),
        section_id=section_id,
        table_id=table_id,
        page_numbers=[10 if side == "SOURCE" else 12],
        doc_item_refs=[f"#/{name}/{side.lower()}"],
        locator={},
        snapshot=snapshot or {"text_excerpt": f"{name} {side} evidence"},
    )


def section_item(
    name: str,
    ordinal: int,
    *,
    change_type: str = "MODIFIED",
    source_section_id: uuid.UUID | None = None,
    target_section_id: uuid.UUID | None = None,
    result: dict[str, object] | None = None,
) -> ComparisonItem:
    item_id = stable_uuid(f"section-item:{name}")
    source_section_id = source_section_id or stable_uuid(f"section-source:{name}")
    target_section_id = target_section_id or stable_uuid(f"section-target:{name}")
    item = ComparisonItem(
        id=item_id,
        comparison_id=stable_uuid("comparison"),
        item_key=f"section:{name}",
        item_type="SECTION",
        source_section_id=source_section_id,
        target_section_id=target_section_id,
        alignment_method="STRUCTURAL_PATH",
        alignment_score=1.0,
        change_type=change_type,
        result=result
        or {
            "schema_version": 1,
            "prose_changed": True,
            "structural_changes": {
                "heading_changed": False,
                "level_changed": False,
                "position_changed": False,
            },
        },
        ordinal=ordinal,
    )
    item.evidence.extend(
        [
            evidence(item.id, name, "SOURCE", section_id=source_section_id),
            evidence(item.id, name, "TARGET", section_id=target_section_id),
        ]
    )
    return item


def table_item(
    name: str,
    ordinal: int,
    *,
    parent_item_id: uuid.UUID | None,
    source_section_id: uuid.UUID | None,
    target_section_id: uuid.UUID | None,
    change_type: str = "MODIFIED",
) -> ComparisonItem:
    item_id = stable_uuid(f"table-item:{name}")
    source_table_id = stable_uuid(f"table-source:{name}")
    target_table_id = stable_uuid(f"table-target:{name}")
    item = ComparisonItem(
        id=item_id,
        comparison_id=stable_uuid("comparison"),
        parent_item_id=parent_item_id,
        item_key=f"table:{name}",
        item_type="TABLE",
        source_section_id=source_section_id,
        target_section_id=target_section_id,
        source_table_id=source_table_id,
        target_table_id=target_table_id,
        alignment_method="EXACT_HEADERS",
        alignment_score=1.0,
        change_type=change_type,
        result={
            "schema_version": 1,
            "source_headers": ["Entity", "Value"],
            "target_headers": ["Entity", "Value"],
            "numeric_changes": 0,
        },
        ordinal=ordinal,
    )
    item.evidence.extend(
        [
            evidence(
                item.id,
                name,
                "SOURCE",
                section_id=source_section_id,
                table_id=source_table_id,
                snapshot={"caption": name, "headers": ["Entity", "Value"]},
            ),
            evidence(
                item.id,
                name,
                "TARGET",
                section_id=target_section_id,
                table_id=target_table_id,
                snapshot={"caption": name, "headers": ["Entity", "Value"]},
            ),
        ]
    )
    return item


def numeric_item(
    name: str,
    ordinal: int,
    table: ComparisonItem,
    *,
    row_key: str,
    column: str,
    source: str,
    target: str,
    absolute: str,
    relative: str | None,
    percentage_points: str | None,
    reason: str | None = None,
) -> ComparisonItem:
    item_id = stable_uuid(f"numeric-item:{name}")
    result: dict[str, object] = {
        "schema_version": 1,
        "row_key": row_key,
        "column": column,
        "source_raw": source,
        "target_raw": target,
        "comparable": True,
        "source_value": source.rstrip("%"),
        "target_value": target.rstrip("%"),
        "absolute_delta": absolute,
        "relative_percentage_change": relative,
        "percentage_point_delta": percentage_points,
    }
    if reason is not None:
        result["reason"] = reason
    item = ComparisonItem(
        id=item_id,
        comparison_id=stable_uuid("comparison"),
        parent_item_id=table.id,
        item_key=f"numeric:{name}",
        item_type="NUMERIC",
        source_section_id=table.source_section_id,
        target_section_id=table.target_section_id,
        source_table_id=table.source_table_id,
        target_table_id=table.target_table_id,
        alignment_method="ROW_COLUMN_KEY",
        alignment_score=1.0,
        change_type="MODIFIED",
        result=result,
        ordinal=ordinal,
    )
    item.evidence.extend(
        [
            evidence(
                item.id,
                name,
                "SOURCE",
                section_id=table.source_section_id,
                table_id=table.source_table_id,
                snapshot={"raw_value": source, "row_key": row_key, "column": column},
            ),
            evidence(
                item.id,
                name,
                "TARGET",
                section_id=table.target_section_id,
                table_id=table.target_table_id,
                snapshot={"raw_value": target, "row_key": row_key, "column": column},
            ),
        ]
    )
    return item


def build_family(numeric_count: int = 3) -> list[ComparisonItem]:
    section = section_item("results", 1)
    table = table_item(
        "performance",
        2,
        parent_item_id=section.id,
        source_section_id=section.source_section_id,
        target_section_id=section.target_section_id,
    )
    numerics = [
        numeric_item(
            f"metric-{index}",
            3 + index,
            table,
            row_key=f"OBJ-{100 + index}",
            column="Success Rate" if index % 2 == 0 else "Tests",
            source=f"{70 + index}%" if index % 2 == 0 else str(30 + index),
            target=f"{75 + index}%" if index % 2 == 0 else str(40 + index),
            absolute="5" if index % 2 == 0 else "10",
            relative="7.14" if index % 2 == 0 else "33.33",
            percentage_points="5" if index % 2 == 0 else None,
        )
        for index in range(numeric_count)
    ]
    return [section, table, *numerics]


def all_evidence_ids(items: Sequence[ComparisonItem]) -> set[uuid.UUID]:
    return {entry.id for item in items for entry in item.evidence}


def test_modified_section_groups_table_and_numeric_facts_without_numeric_packets() -> None:
    items = build_family(3)
    result = AnalysisPacketBuilder(settings()).build(items)

    assert len(result.packets) == 1
    packet = result.packets[0]
    assert packet.packet_type == "SECTION"
    assert packet.sequence == 1
    assert len(packet.numeric_facts) == 3
    assert all(fact.numeric_fact_id.startswith("numeric:") for fact in packet.numeric_facts)
    assert {finding.item_type for finding in packet.findings} == {"SECTION", "TABLE"}
    assert not any(finding.item_type == "NUMERIC" for finding in packet.findings)
    assert set(packet.allowed_evidence_ids) <= all_evidence_ids(items)
    assert set(packet.numeric_fact_ids) == {fact.numeric_fact_id for fact in packet.numeric_facts}
    assert result.coverage.selected_items == len(items)


def test_unchanged_and_page_only_sections_are_skipped() -> None:
    unchanged = section_item("unchanged", 1, change_type="UNCHANGED")
    page_only = section_item(
        "moved",
        2,
        result={
            "schema_version": 1,
            "prose_changed": False,
            "structural_changes": {
                "heading_changed": False,
                "level_changed": False,
                "position_changed": True,
            },
        },
    )

    result = AnalysisPacketBuilder(settings()).build([unchanged, page_only])

    assert result.packets == []
    assert result.coverage.skipped_unchanged_items == 1
    assert result.coverage.skipped_page_only_sections == 1


def test_percentage_point_changes_are_prioritized_before_relative_changes() -> None:
    section = section_item("results", 1)
    table = table_item(
        "metrics",
        2,
        parent_item_id=section.id,
        source_section_id=section.source_section_id,
        target_section_id=section.target_section_id,
    )
    relative = numeric_item(
        "relative",
        3,
        table,
        row_key="OBJ-1",
        column="Tests",
        source="10",
        target="40",
        absolute="30",
        relative="300",
        percentage_points=None,
    )
    percentage = numeric_item(
        "percentage",
        4,
        table,
        row_key="OBJ-2",
        column="Success",
        source="60%",
        target="65%",
        absolute="5",
        relative="8.33",
        percentage_points="5",
    )

    packet = (
        AnalysisPacketBuilder(settings()).build([section, table, relative, percentage]).packets[0]
    )

    assert [fact.comparison_item_id for fact in packet.numeric_facts] == [
        percentage.id,
        relative.id,
    ]


def test_numeric_groups_split_without_separating_source_target_evidence() -> None:
    items = build_family(5)
    constrained = settings(
        analysis_packet_max_evidence=6,
        analysis_packet_max_numeric_changes=20,
        analysis_packet_max_characters=30000,
    )

    result = AnalysisPacketBuilder(constrained).build(items)

    assert len(result.packets) == 4
    assert result.packets[0].packet_key.endswith(":core")
    table_packets = [packet for packet in result.packets if packet.numeric_facts]
    assert [len(packet.numeric_facts) for packet in table_packets] == [2, 2, 1]
    for packet in table_packets:
        for fact in packet.numeric_facts:
            assert len(fact.evidence_ids) == 2
            assert set(fact.evidence_ids) <= set(packet.allowed_evidence_ids)
        assert len(packet.allowed_evidence_ids) <= 6


def test_added_removed_table_is_grouped_with_matching_section_without_parent_item_id() -> None:
    source_section_id = stable_uuid("removed-source-section")
    section = section_item(
        "removed-section",
        1,
        change_type="REMOVED",
        source_section_id=source_section_id,
        target_section_id=None,
    )
    section.target_section_id = None
    table = table_item(
        "removed-table",
        2,
        parent_item_id=None,
        source_section_id=source_section_id,
        target_section_id=None,
        change_type="REMOVED",
    )
    table.target_section_id = None
    table.target_table_id = None

    result = AnalysisPacketBuilder(settings()).build([section, table])

    assert len(result.packets) == 1
    assert result.packets[0].packet_type == "ADDED_REMOVED"
    assert {finding.comparison_item_id for finding in result.packets[0].findings} == {
        section.id,
        table.id,
    }


def test_packet_limit_is_explicit_in_coverage() -> None:
    first = section_item("alpha", 1)
    second = section_item("beta", 2)

    result = AnalysisPacketBuilder(settings(analysis_max_packets=1)).build([first, second])

    assert len(result.packets) == 1
    assert result.coverage.omitted_packet_count == 1
    assert len(result.coverage.omitted_item_ids) == 1
    assert result.coverage.selected_items == 1


def test_packet_fingerprint_is_stable_and_changes_with_authoritative_input() -> None:
    items = build_family(1)
    builder = AnalysisPacketBuilder(settings())
    first = builder.build(items).packets[0]
    second = builder.build(items).packets[0]

    assert first.packet_input_fingerprint == second.packet_input_fingerprint

    numeric = next(item for item in items if item.item_type == "NUMERIC")
    numeric.result = {**numeric.result, "absolute_delta": "999"}
    changed = builder.build(items).packets[0]
    assert changed.packet_input_fingerprint != first.packet_input_fingerprint


def test_numeric_fact_exposes_exact_and_canonical_presentations() -> None:
    items = build_family(1)
    numeric = next(item for item in items if item.item_type == "NUMERIC")
    numeric.result = {
        **numeric.result,
        "relative_percentage_change": "75.10170870626525630593978845",
        "percentage_point_delta": "-2.345",
    }

    first = (
        AnalysisPacketBuilder(settings(analysis_packet_format_version=2)).build(items).packets[0]
    )
    second = (
        AnalysisPacketBuilder(settings(analysis_packet_format_version=2)).build(items).packets[0]
    )
    fact = first.numeric_facts[0]

    assert fact.relative_percentage_change == "75.10170870626525630593978845"
    assert fact.relative_percentage_change_display == "75.10%"
    assert fact.percentage_point_delta == "-2.345"
    assert fact.percentage_point_delta_display == "-2.35 percentage points"
    assert fact.numeric_presentation_policy_version == 1
    assert (
        first.model_dump(mode="json")["numeric_facts"][0]["relative_percentage_change_display"]
        == "75.10%"
    )
    assert first.packet_input_fingerprint == second.packet_input_fingerprint


def test_packet_format_version_changes_packet_fingerprint() -> None:
    items = build_family(1)
    version_one = AnalysisPacketBuilder(settings(analysis_packet_format_version=1)).build(items)
    version_two = AnalysisPacketBuilder(settings(analysis_packet_format_version=2)).build(items)

    assert (
        version_one.packets[0].packet_input_fingerprint
        != version_two.packets[0].packet_input_fingerprint
    )


def test_indivisible_oversized_evidence_fails_instead_of_silent_truncation() -> None:
    section = section_item("oversized", 1)
    section.evidence[0].snapshot = {"text_excerpt": "x" * 4000}
    tiny = settings(analysis_packet_max_characters=500)

    with pytest.raises(AnalysisPacketConstructionError, match="exceeds configured packet limits"):
        AnalysisPacketBuilder(tiny).build([section])
