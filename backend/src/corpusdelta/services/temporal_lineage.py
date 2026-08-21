import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

from sqlalchemy.orm import Session

from corpusdelta.models.comparison import (
    ChangeType,
    Comparison,
    ComparisonItem,
    ComparisonItemType,
    ComparisonStatus,
)
from corpusdelta.repositories.comparisons import ComparisonRepository
from corpusdelta.schemas.temporal_lineage import (
    EvolutionEventType,
    NumericPointKind,
    NumericTemporalPoint,
    NumericTemporalSeries,
    NumericTrend,
    StructuralLineageKind,
    StructuralTemporalLineage,
    StructuralTemporalPoint,
    TemporalAuthorityReference,
    TemporalEvolutionEvent,
    TemporalLineageBreak,
    TemporalLineageResult,
)
from corpusdelta.schemas.temporal_plan import TemporalAnalysisPlan, TemporalPair
from corpusdelta.services.comparison_identity import fingerprint
from corpusdelta.services.temporal import normalized_text, parse_numeric

TEMPORAL_LINEAGE_VERSION = 1


class _LineageRepository(Protocol):
    def get(self, comparison_id: uuid.UUID, *, for_update: bool = False) -> Comparison | None: ...

    def all_items_with_evidence(self, comparison_id: uuid.UUID) -> list[ComparisonItem]: ...


@dataclass
class _StructuralBuilder:
    kind: StructuralLineageKind
    points: list[StructuralTemporalPoint] = field(default_factory=list)
    events: list[TemporalEvolutionEvent] = field(default_factory=list)
    target_section_id: uuid.UUID | None = None


@dataclass
class _NumericBuilder:
    row_key: str
    column: str
    points: list[NumericTemporalPoint] = field(default_factory=list)
    authority: list[TemporalAuthorityReference] = field(default_factory=list)
    signs: list[int] = field(default_factory=list)
    broken: bool = False


def _authority(item: ComparisonItem) -> TemporalAuthorityReference:
    return TemporalAuthorityReference(
        comparison_id=item.comparison_id,
        comparison_item_id=item.id,
        evidence_ids=tuple(sorted((evidence.id for evidence in item.evidence), key=str)),
    )


def _canonical_item(item: ComparisonItem) -> dict[str, Any]:
    return {
        "id": str(item.id),
        "ordinal": item.ordinal,
        "type": item.item_type,
        "change": item.change_type,
        "source_section": str(item.source_section_id) if item.source_section_id else None,
        "target_section": str(item.target_section_id) if item.target_section_id else None,
        "source_table": str(item.source_table_id) if item.source_table_id else None,
        "target_table": str(item.target_table_id) if item.target_table_id else None,
        "result": item.result,
        "evidence_ids": [str(value) for value in _authority(item).evidence_ids],
    }


class TemporalLineageService:
    """Chain exact M4 identities without creating new analytical authority."""

    def __init__(
        self,
        repository_factory: Callable[[Session], _LineageRepository] = ComparisonRepository,
    ) -> None:
        self.repository_factory = repository_factory

    def build(self, session: Session, plan: TemporalAnalysisPlan) -> TemporalLineageResult:
        repository = self.repository_factory(session)
        structural: list[_StructuralBuilder] = []
        numeric: list[_NumericBuilder] = []
        breaks: list[TemporalLineageBreak] = []
        active_structural: dict[tuple[StructuralLineageKind, uuid.UUID], _StructuralBuilder] = {}
        active_numeric: dict[tuple[uuid.UUID, str, str], _NumericBuilder] = {}
        consumed: list[dict[str, Any]] = []
        boundaries: list[dict[str, Any]] = []

        for pair in plan.pairs:
            comparison = repository.get(pair.comparison_id) if pair.comparison_id else None
            if pair.comparison_state != "READY" or not self._comparison_matches(comparison, pair):
                reason = (
                    pair.comparison_state
                    if pair.comparison_state != "READY"
                    else "READY_COMPARISON_UNAVAILABLE_OR_CHANGED"
                )
                boundary = self._break(pair, "PLAN_BOUNDARY", reason)
                breaks.append(boundary)
                boundaries.append(boundary.model_dump(mode="json"))
                for builder in {id(value): value for value in active_structural.values()}.values():
                    builder.events.append(
                        TemporalEvolutionEvent(
                            event_type=EvolutionEventType.LINEAGE_BREAK,
                            year=pair.target_year,
                        )
                    )
                active_structural.clear()
                active_numeric.clear()
                continue
            assert comparison is not None
            items = sorted(
                repository.all_items_with_evidence(comparison.id),
                key=lambda item: (item.ordinal, str(item.id)),
            )
            consumed.append(self._comparison_identity(comparison, items))
            accepted_tables = self._process_structural_pair(
                pair, items, structural, active_structural, breaks
            )
            self._process_numeric_pair(
                pair,
                items,
                accepted_tables,
                numeric,
                active_numeric,
                breaks,
            )

        structural_models = tuple(self._structural_model(item) for item in structural)
        numeric_models = tuple(self._numeric_model(item) for item in numeric)
        ordered_breaks = tuple(
            sorted(
                breaks,
                key=lambda value: (
                    value.source_year,
                    value.target_year,
                    value.break_type,
                    str(value.authority.comparison_item_id) if value.authority else "",
                ),
            )
        )
        identity = {
            "temporal_plan_fingerprint": plan.temporal_plan_fingerprint,
            "temporal_lineage_version": TEMPORAL_LINEAGE_VERSION,
            "comparisons": consumed,
            "boundaries": boundaries,
            "structural_lineages": [item.model_dump(mode="json") for item in structural_models],
            "numeric_series": [item.model_dump(mode="json") for item in numeric_models],
            "breaks": [item.model_dump(mode="json") for item in ordered_breaks],
        }
        return TemporalLineageResult(
            family_key=plan.family_key,
            temporal_plan_fingerprint=plan.temporal_plan_fingerprint,
            temporal_lineage_version=TEMPORAL_LINEAGE_VERSION,
            temporal_lineage_fingerprint=fingerprint(identity),
            structural_lineages=structural_models,
            numeric_series=numeric_models,
            breaks=ordered_breaks,
        )

    @staticmethod
    def _comparison_matches(comparison: Comparison | None, pair: TemporalPair) -> bool:
        return bool(
            comparison
            and comparison.status == ComparisonStatus.READY.value
            and comparison.source_document_id == pair.source_document_id
            and comparison.target_document_id == pair.target_document_id
            and comparison.comparison_config_fingerprint == pair.comparison_config_fingerprint
            and comparison.source_snapshot_fingerprint == pair.source_snapshot_fingerprint
            and comparison.target_snapshot_fingerprint == pair.target_snapshot_fingerprint
        )

    @staticmethod
    def _comparison_identity(comparison: Comparison, items: list[ComparisonItem]) -> dict[str, Any]:
        return {
            "comparison_id": str(comparison.id),
            "source_document_id": str(comparison.source_document_id),
            "target_document_id": str(comparison.target_document_id),
            "configuration_fingerprint": comparison.comparison_config_fingerprint,
            "source_snapshot_fingerprint": comparison.source_snapshot_fingerprint,
            "target_snapshot_fingerprint": comparison.target_snapshot_fingerprint,
            "items": [_canonical_item(item) for item in items],
        }

    def _process_structural_pair(
        self,
        pair: TemporalPair,
        items: list[ComparisonItem],
        lineages: list[_StructuralBuilder],
        active: dict[tuple[StructuralLineageKind, uuid.UUID], _StructuralBuilder],
        breaks: list[TemporalLineageBreak],
    ) -> set[tuple[uuid.UUID, uuid.UUID]]:
        accepted_tables: set[tuple[uuid.UUID, uuid.UUID]] = set()
        for item in items:
            if item.item_type not in {
                ComparisonItemType.SECTION.value,
                ComparisonItemType.TABLE.value,
            }:
                continue
            kind = StructuralLineageKind(item.item_type)
            source_id = (
                item.source_section_id
                if kind == StructuralLineageKind.SECTION
                else item.source_table_id
            )
            target_id = (
                item.target_section_id
                if kind == StructuralLineageKind.SECTION
                else item.target_table_id
            )
            authority = _authority(item)
            if item.change_type == ChangeType.UNRESOLVED.value:
                breaks.append(self._break(pair, "LINEAGE_BREAK", "UNRESOLVED", authority))
                if source_id:
                    unresolved_builder = (
                        active.pop((kind, source_id)) if (kind, source_id) in active else None
                    )
                    if unresolved_builder:
                        unresolved_builder.events.append(
                            TemporalEvolutionEvent(
                                event_type=EvolutionEventType.LINEAGE_BREAK,
                                year=pair.target_year,
                                authority=authority,
                            )
                        )
                continue
            if item.change_type == ChangeType.ADDED.value and target_id:
                builder = _StructuralBuilder(kind=kind)
                builder.points.append(self._structural_point(pair, item, target_id, False, kind))
                builder.events.append(
                    TemporalEvolutionEvent(
                        event_type=EvolutionEventType.ADDED,
                        year=pair.target_year,
                        authority=authority,
                    )
                )
                builder.target_section_id = item.target_section_id
                lineages.append(builder)
                active[(kind, target_id)] = builder
                continue
            if item.change_type == ChangeType.REMOVED.value and source_id:
                removed_builder = (
                    active.pop((kind, source_id))
                    if (kind, source_id) in active
                    else _StructuralBuilder(kind=kind)
                )
                if not removed_builder.points:
                    removed_builder.points.append(
                        self._structural_point(pair, item, source_id, True, kind)
                    )
                    lineages.append(removed_builder)
                removed_builder.events.append(
                    TemporalEvolutionEvent(
                        event_type=EvolutionEventType.REMOVED,
                        year=pair.target_year,
                        authority=authority,
                    )
                )
                continue
            if not source_id or not target_id:
                breaks.append(self._break(pair, "LINEAGE_BREAK", "NULL_BRIDGE_ID", authority))
                if source_id and (kind, source_id) in active:
                    active.pop((kind, source_id)).events.append(
                        TemporalEvolutionEvent(
                            event_type=EvolutionEventType.LINEAGE_BREAK,
                            year=pair.target_year,
                            authority=authority,
                        )
                    )
                continue
            matched_builder: _StructuralBuilder | None = (
                active.pop((kind, source_id)) if (kind, source_id) in active else None
            )
            section_conflict = bool(
                kind == StructuralLineageKind.TABLE
                and matched_builder
                and matched_builder.target_section_id
                and item.source_section_id
                and matched_builder.target_section_id != item.source_section_id
            )
            if section_conflict:
                breaks.append(
                    self._break(pair, "LINEAGE_BREAK", "CONFLICTING_SECTION_IDENTITY", authority)
                )
                assert matched_builder is not None
                matched_builder.events.append(
                    TemporalEvolutionEvent(
                        event_type=EvolutionEventType.LINEAGE_BREAK,
                        year=pair.target_year,
                        authority=authority,
                    )
                )
                matched_builder = None
            if matched_builder is None:
                matched_builder = _StructuralBuilder(kind=kind)
                matched_builder.points.append(
                    self._structural_point(pair, item, source_id, True, kind)
                )
                lineages.append(matched_builder)
            matched_builder.points.append(
                self._structural_point(pair, item, target_id, False, kind)
            )
            event_type = (
                EvolutionEventType.MODIFIED_ACROSS_EDITIONS
                if item.change_type == ChangeType.MODIFIED.value
                else EvolutionEventType.CONTINUED
            )
            matched_builder.events.append(
                TemporalEvolutionEvent(
                    event_type=event_type, year=pair.target_year, authority=authority
                )
            )
            matched_builder.target_section_id = item.target_section_id
            active[(kind, target_id)] = matched_builder
            if kind == StructuralLineageKind.TABLE and not section_conflict:
                accepted_tables.add((source_id, target_id))
        return accepted_tables

    @staticmethod
    def _structural_point(
        pair: TemporalPair,
        item: ComparisonItem,
        entity_id: uuid.UUID,
        source: bool,
        kind: StructuralLineageKind,
    ) -> StructuralTemporalPoint:
        return StructuralTemporalPoint(
            document_id=pair.source_document_id if source else pair.target_document_id,
            year=pair.source_year if source else pair.target_year,
            entity_id=entity_id,
            kind=kind,
            m4_change_type=item.change_type,
            authority=_authority(item),
        )

    def _process_numeric_pair(
        self,
        pair: TemporalPair,
        items: list[ComparisonItem],
        accepted_tables: set[tuple[uuid.UUID, uuid.UUID]],
        series: list[_NumericBuilder],
        active: dict[tuple[uuid.UUID, str, str], _NumericBuilder],
        breaks: list[TemporalLineageBreak],
    ) -> None:
        previously_active = set(active)
        seen: set[tuple[uuid.UUID, str, str]] = set()
        for item in items:
            if item.item_type != ComparisonItemType.NUMERIC.value:
                continue
            if (
                item.source_table_id is None
                or item.target_table_id is None
                or (item.source_table_id, item.target_table_id) not in accepted_tables
            ):
                breaks.append(
                    self._break(
                        pair, "LINEAGE_BREAK", "TABLE_LINEAGE_UNAVAILABLE", _authority(item)
                    )
                )
                continue
            row = normalized_text(str(item.result.get("row_key", "")))
            column = normalized_text(str(item.result.get("column", "")))
            key = (item.source_table_id, row, column)
            seen.add(key)
            parsed = self._numeric_values(item)
            if parsed is None:
                breaks.append(
                    self._break(
                        pair, "LINEAGE_BREAK", "NON_COMPARABLE_NUMERIC_AUTHORITY", _authority(item)
                    )
                )
                continue
            source_value, target_value, kind, sign = parsed
            builder = active.pop(key, None)
            if builder and (
                Decimal(builder.points[-1].value) != source_value or builder.points[-1].kind != kind
            ):
                builder.broken = True
                breaks.append(
                    self._break(pair, "LINEAGE_BREAK", "MIDDLE_VALUE_CONFLICT", _authority(item))
                )
                builder = None
            if builder is None:
                builder = _NumericBuilder(row_key=row, column=column)
                builder.points.append(self._numeric_point(pair, item, source_value, kind, True))
                series.append(builder)
            builder.points.append(self._numeric_point(pair, item, target_value, kind, False))
            builder.authority.append(_authority(item))
            builder.signs.append(sign)
            active[(item.target_table_id, row, column)] = builder

        for key in previously_active:
            builder = active.get(key)
            if builder is None:
                continue
            source_table, _row, _column = key
            if key not in seen and any(source_table == left for left, _right in accepted_tables):
                builder.broken = True
                breaks.append(self._break(pair, "LINEAGE_BREAK", "NUMERIC_ITEM_ABSENT"))
                active.pop(key, None)

    @staticmethod
    def _numeric_values(
        item: ComparisonItem,
    ) -> tuple[Decimal, Decimal, NumericPointKind, int] | None:
        try:
            source = Decimal(str(item.result["source_value"]))
            target = Decimal(str(item.result["target_value"]))
            delta = Decimal(str(item.result["absolute_delta"]))
        except (KeyError, InvalidOperation):
            return None
        source_raw = parse_numeric(item.result.get("source_raw"))
        target_raw = parse_numeric(item.result.get("target_raw"))
        if not source_raw.comparable or not target_raw.comparable:
            return None
        if source_raw.is_percentage != target_raw.is_percentage:
            return None
        kind = NumericPointKind.PERCENT if source_raw.is_percentage else NumericPointKind.NUMBER
        sign = 1 if delta > 0 else -1 if delta < 0 else 0
        return source, target, kind, sign

    @staticmethod
    def _numeric_point(
        pair: TemporalPair,
        item: ComparisonItem,
        value: Decimal,
        kind: NumericPointKind,
        source: bool,
    ) -> NumericTemporalPoint:
        assert item.source_table_id is not None and item.target_table_id is not None
        return NumericTemporalPoint(
            document_id=pair.source_document_id if source else pair.target_document_id,
            year=pair.source_year if source else pair.target_year,
            table_id=item.source_table_id if source else item.target_table_id,
            value=str(value),
            raw_value=item.result.get("source_raw" if source else "target_raw"),
            kind=kind,
            authority=_authority(item),
        )

    @staticmethod
    def _structural_model(builder: _StructuralBuilder) -> StructuralTemporalLineage:
        identity = {
            "kind": builder.kind.value,
            "points": [
                [str(point.document_id), point.year, str(point.entity_id)]
                for point in builder.points
            ],
        }
        return StructuralTemporalLineage(
            lineage_id=fingerprint(identity),
            kind=builder.kind,
            points=tuple(builder.points),
            events=tuple(builder.events),
        )

    @staticmethod
    def _numeric_model(builder: _NumericBuilder) -> NumericTemporalSeries:
        positive = any(sign > 0 for sign in builder.signs)
        negative = any(sign < 0 for sign in builder.signs)
        if builder.broken or not builder.signs or any(sign == 0 for sign in builder.signs):
            trend = NumericTrend.INDETERMINATE
        elif positive and negative:
            trend = NumericTrend.REVERSAL
        elif positive:
            trend = NumericTrend.INCREASING
        else:
            trend = NumericTrend.DECREASING
        identity = {
            "row": builder.row_key,
            "column": builder.column,
            "points": [
                [str(point.document_id), point.year, str(point.table_id), point.value, point.kind]
                for point in builder.points
            ],
        }
        return NumericTemporalSeries(
            series_id=fingerprint(identity),
            normalized_row_key=builder.row_key,
            normalized_column=builder.column,
            points=tuple(builder.points),
            trend=trend,
            authority=tuple(builder.authority),
        )

    @staticmethod
    def _break(
        pair: TemporalPair,
        break_type: str,
        reason: str,
        authority: TemporalAuthorityReference | None = None,
    ) -> TemporalLineageBreak:
        return TemporalLineageBreak(
            break_type=break_type,
            source_document_id=pair.source_document_id,
            source_year=pair.source_year,
            target_document_id=pair.target_document_id,
            target_year=pair.target_year,
            reason=reason,
            authority=authority,
        )
