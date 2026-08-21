import uuid
from copy import deepcopy
from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from corpusdelta.models.comparison import Comparison, ComparisonEvidence, ComparisonItem
from corpusdelta.schemas.temporal_plan import TemporalAnalysisPlan, TemporalEdition, TemporalPair
from corpusdelta.services.temporal_lineage import TemporalLineageService


def uid(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"temporal-lineage:{name}")


def authority(item: ComparisonItem, side: str = "SOURCE") -> None:
    item.evidence.append(
        ComparisonEvidence(
            id=uid(f"evidence:{item.id}:{side}"),
            comparison_item_id=item.id,
            side=side,
            document_id=uid(f"evidence-document:{item.id}:{side}"),
            page_numbers=[1],
            doc_item_refs=[],
            locator={},
            snapshot={"excerpt": "deterministic"},
        )
    )


def comparison(name: str, source: str, target: str) -> Comparison:
    return Comparison(
        id=uid(f"comparison:{name}"),
        source_document_id=uid(source),
        target_document_id=uid(target),
        status="READY",
        algorithm_version=1,
        comparison_config_fingerprint="c" * 64,
        source_snapshot_fingerprint="s" * 64,
        target_snapshot_fingerprint="t" * 64,
        summary={},
        metrics={},
    )


def item(
    comparison_id: uuid.UUID,
    name: str,
    kind: str,
    change: str,
    source: uuid.UUID | None,
    target: uuid.UUID | None,
    *,
    source_section: uuid.UUID | None = None,
    target_section: uuid.UUID | None = None,
    result: dict[str, object] | None = None,
    ordinal: int = 0,
) -> ComparisonItem:
    value = ComparisonItem(
        id=uid(f"item:{name}"),
        comparison_id=comparison_id,
        item_key=name,
        item_type=kind,
        source_section_id=source if kind == "SECTION" else source_section,
        target_section_id=target if kind == "SECTION" else target_section,
        source_table_id=source if kind in {"TABLE", "NUMERIC"} else None,
        target_table_id=target if kind in {"TABLE", "NUMERIC"} else None,
        alignment_method="EXACT",
        alignment_score=1.0,
        change_type=change,
        result=result or {"schema_version": 1},
        ordinal=ordinal,
    )
    authority(value)
    return value


class Repo:
    def __init__(self, comparisons: list[Comparison], items: dict[uuid.UUID, list[ComparisonItem]]):
        self.comparisons = {value.id: value for value in comparisons}
        self.item_map = items

    def get(self, comparison_id: uuid.UUID, *, for_update: bool = False) -> Comparison | None:
        return self.comparisons.get(comparison_id)

    def all_items_with_evidence(self, comparison_id: uuid.UUID) -> list[ComparisonItem]:
        return list(self.item_map[comparison_id])


def plan(
    comparisons: list[Comparison],
    states: list[str] | None = None,
    plan_fingerprint: str = "p" * 64,
) -> TemporalAnalysisPlan:
    documents = [uid("a"), uid("b"), uid("c")]
    years = [2024, 2025, 2026]
    states = states or ["READY", "READY"]
    pairs = []
    for index in range(2):
        current = comparisons[index] if index < len(comparisons) else None
        pairs.append(
            TemporalPair(
                source_document_id=documents[index],
                source_year=years[index],
                target_document_id=documents[index + 1],
                target_year=years[index + 1],
                source_snapshot_fingerprint="s" * 64,
                target_snapshot_fingerprint="t" * 64,
                comparison_config_fingerprint="c" * 64,
                comparison_id=current.id if current and states[index] == "READY" else None,
                comparison_state=states[index],
            )
        )
    return TemporalAnalysisPlan(
        family_key="generic_report",
        editions=[
            TemporalEdition(document_id=document, year=year, snapshot_fingerprint="s" * 64)
            for document, year in zip(documents, years, strict=True)
        ],
        pairs=pairs,
        temporal_plan_version=1,
        temporal_plan_fingerprint=plan_fingerprint,
    )


def build(comparisons: list[Comparison], item_map: dict[uuid.UUID, list[ComparisonItem]], **kwargs):
    repository = Repo(comparisons, item_map)
    service = TemporalLineageService(repository_factory=lambda _session: repository)
    return service.build(MagicMock(spec=Session), plan(comparisons, **kwargs))


def test_exact_section_bridge_and_modified_event_across_three_editions() -> None:
    first, second = comparison("ab", "a", "b"), comparison("bc", "b", "c")
    a, b, c = uid("section-a"), uid("section-b"), uid("section-c")
    first_item = item(first.id, "ab-section", "SECTION", "MODIFIED", a, b)
    second_item = item(second.id, "bc-section", "SECTION", "UNCHANGED", b, c)

    result = build([first, second], {first.id: [first_item], second.id: [second_item]})

    assert len(result.structural_lineages) == 1
    assert [point.entity_id for point in result.structural_lineages[0].points] == [a, b, c]
    assert [event.event_type for event in result.structural_lineages[0].events] == [
        "MODIFIED_ACROSS_EDITIONS",
        "CONTINUED",
    ]
    assert result.structural_lineages[0].points[0].authority.evidence_ids


def test_added_starts_lineage_removed_terminates_and_unresolved_breaks() -> None:
    first, second = comparison("ab", "a", "b"), comparison("bc", "b", "c")
    b = uid("section-added")
    added = item(first.id, "added", "SECTION", "ADDED", None, b)
    removed = item(second.id, "removed", "SECTION", "REMOVED", b, None)
    unresolved = item(
        second.id, "uncertain", "SECTION", "UNRESOLVED", uid("x"), uid("y"), ordinal=1
    )

    result = build([first, second], {first.id: [added], second.id: [removed, unresolved]})

    assert [event.event_type for event in result.structural_lineages[0].events] == [
        "ADDED",
        "REMOVED",
    ]
    assert any(value.reason == "UNRESOLVED" and value.authority for value in result.breaks)


def test_table_section_conflict_does_not_bridge() -> None:
    first, second = comparison("ab", "a", "b"), comparison("bc", "b", "c")
    ta, tb, tc = uid("table-a"), uid("table-b"), uid("table-c")
    first_item = item(
        first.id,
        "table-ab",
        "TABLE",
        "UNCHANGED",
        ta,
        tb,
        source_section=uid("sa"),
        target_section=uid("sb"),
    )
    second_item = item(
        second.id,
        "table-bc",
        "TABLE",
        "UNCHANGED",
        tb,
        tc,
        source_section=uid("other"),
        target_section=uid("sc"),
    )

    result = build([first, second], {first.id: [first_item], second.id: [second_item]})

    assert len(result.structural_lineages) == 2
    assert any(value.reason == "CONFLICTING_SECTION_IDENTITY" for value in result.breaks)


@pytest.mark.parametrize("boundary_state", ["MISSING", "STALE_OR_INCOMPATIBLE"])
def test_plan_boundary_allows_later_independent_ready_pair(boundary_state: str) -> None:
    placeholder = comparison("placeholder", "a", "b")
    second = comparison("bc", "b", "c")
    section_item = item(second.id, "bc", "SECTION", "UNCHANGED", uid("sb"), uid("sc"))

    result = build(
        [placeholder, second],
        {second.id: [section_item]},
        states=[boundary_state, "READY"],
    )

    assert result.breaks[0].break_type == "PLAN_BOUNDARY"
    assert result.breaks[0].reason == boundary_state
    assert len(result.structural_lineages) == 1


def numeric_result(source: str, target: str, *, percent: bool = False) -> dict[str, object]:
    source_raw = f"{source}%" if percent else source
    target_raw = f"{target}%" if percent else target
    return {
        "schema_version": 1,
        "row_key": "Metric A",
        "column": "Total",
        "source_raw": source_raw,
        "target_raw": target_raw,
        "source_value": source,
        "target_value": target,
        "absolute_delta": str(float(target) - float(source)),
        "comparable": True,
    }


def numeric_fixture(values: tuple[str, str, str], *, second_percent: bool = False):
    first, second = comparison("ab", "a", "b"), comparison("bc", "b", "c")
    ta, tb, tc = uid("ta"), uid("tb"), uid("tc")
    table_ab = item(first.id, "table-ab", "TABLE", "UNCHANGED", ta, tb)
    number_ab = item(
        first.id,
        "number-ab",
        "NUMERIC",
        "MODIFIED",
        ta,
        tb,
        result=numeric_result(values[0], values[1]),
        ordinal=1,
    )
    table_bc = item(second.id, "table-bc", "TABLE", "UNCHANGED", tb, tc)
    number_bc = item(
        second.id,
        "number-bc",
        "NUMERIC",
        "MODIFIED",
        tb,
        tc,
        result=numeric_result(values[1], values[2], percent=second_percent),
        ordinal=1,
    )
    return [first, second], {first.id: [table_ab, number_ab], second.id: [table_bc, number_bc]}


def test_numeric_increasing_decreasing_and_reversal_trends() -> None:
    increasing = build(*numeric_fixture(("1", "2", "3")))
    decreasing = build(*numeric_fixture(("3", "2", "1")))
    reversal = build(*numeric_fixture(("1", "3", "2")))

    assert increasing.numeric_series[0].trend == "INCREASING"
    assert decreasing.numeric_series[0].trend == "DECREASING"
    assert reversal.numeric_series[0].trend == "REVERSAL"
    assert [point.year for point in increasing.numeric_series[0].points] == [2024, 2025, 2026]


def test_middle_value_or_numeric_kind_conflict_breaks_series() -> None:
    comparisons, item_map = numeric_fixture(("1", "2", "3"))
    item_map[comparisons[1].id][1].result["source_value"] = "9"
    conflict = build(comparisons, item_map)
    percent_mismatch = build(*numeric_fixture(("1", "2", "3"), second_percent=True))

    assert len(conflict.numeric_series) == 2
    assert any(value.reason == "MIDDLE_VALUE_CONFLICT" for value in conflict.breaks)
    assert any(value.reason == "MIDDLE_VALUE_CONFLICT" for value in percent_mismatch.breaks)


def test_missing_numeric_item_does_not_infer_unchanged_value() -> None:
    comparisons, item_map = numeric_fixture(("1", "2", "3"))
    item_map[comparisons[1].id] = item_map[comparisons[1].id][:1]

    result = build(comparisons, item_map)

    assert result.numeric_series[0].trend == "INDETERMINATE"
    assert any(value.reason == "NUMERIC_ITEM_ABSENT" for value in result.breaks)


def test_output_is_order_independent_and_fingerprint_binds_authority() -> None:
    comparisons, item_map = numeric_fixture(("1", "2", "3"))
    baseline = build(comparisons, item_map)
    reordered = build(comparisons, {key: list(reversed(value)) for key, value in item_map.items()})
    changed_map = deepcopy(item_map)
    changed_map[comparisons[0].id][1].result["target_raw"] = "2.0"
    changed = build(comparisons, changed_map)

    evidence_map = deepcopy(item_map)
    evidence_map[comparisons[0].id][1].evidence[0].id = uid("changed-evidence")
    changed_evidence = build(comparisons, evidence_map)

    repository = Repo(comparisons, item_map)
    service = TemporalLineageService(repository_factory=lambda _session: repository)
    changed_plan = service.build(
        MagicMock(spec=Session), plan(comparisons, plan_fingerprint="q" * 64)
    )

    assert baseline == reordered
    assert baseline.temporal_lineage_fingerprint != changed.temporal_lineage_fingerprint
    assert baseline.temporal_lineage_fingerprint != changed_evidence.temporal_lineage_fingerprint
    assert baseline.temporal_lineage_fingerprint != changed_plan.temporal_lineage_fingerprint
