import hashlib
import json
import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from corpusdelta.core.config import Settings
from corpusdelta.models.comparison import (
    ChangeType,
    ComparisonEvidence,
    ComparisonItem,
    ComparisonItemType,
)
from corpusdelta.schemas.interpretation import (
    AnalysisPacket,
    NumericFact,
    PacketBuildCoverage,
    PacketBuildResult,
    PacketEvidence,
    PacketFinding,
    PacketLocalCoverage,
)
from corpusdelta.services.interpretation_numeric_policy import (
    NUMERIC_PRESENTATION_POLICY_VERSION,
    NumericKind,
    render_authoritative_numeric_value,
)


class AnalysisPacketConstructionError(RuntimeError):
    pass


@dataclass(frozen=True)
class _PacketUnit:
    primary_item_id: uuid.UUID
    packet_type: str
    selection_reason: str
    findings: tuple[PacketFinding, ...]
    evidence: tuple[PacketEvidence, ...]
    numeric_facts: tuple[NumericFact, ...]
    key_hint: str
    priority: int


@dataclass
class _PacketDraft:
    packet_key: str
    packet_type: str
    primary_item_id: uuid.UUID
    selection_reason: str
    priority: int
    findings: list[PacketFinding]
    evidence: list[PacketEvidence]
    numeric_facts: list[NumericFact]


class AnalysisPacketBuilder:
    """Build bounded, deterministic M4B inputs from persisted M4 comparison findings."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def build(self, items: Sequence[ComparisonItem]) -> PacketBuildResult:
        ordered = sorted(items, key=lambda item: (item.ordinal, str(item.id)))
        by_id = {item.id: item for item in ordered}
        numeric_by_table = self._numeric_children(ordered)
        section_for_table = self._section_ownership(ordered, by_id)
        tables_by_section: dict[uuid.UUID, list[ComparisonItem]] = defaultdict(list)
        unassigned_tables: list[ComparisonItem] = []

        for item in ordered:
            if item.item_type != ComparisonItemType.TABLE.value:
                continue
            owner = section_for_table.get(item.id)
            if owner is None:
                unassigned_tables.append(item)
            else:
                tables_by_section[owner].append(item)

        skipped_unchanged = sum(item.change_type == ChangeType.UNCHANGED.value for item in ordered)
        skipped_page_only = 0
        eligible_item_ids: set[uuid.UUID] = set()
        units: list[_PacketUnit] = []

        for section in ordered:
            if section.item_type != ComparisonItemType.SECTION.value:
                continue
            changed_tables = [
                table
                for table in tables_by_section.get(section.id, [])
                if table.change_type != ChangeType.UNCHANGED.value or numeric_by_table.get(table.id)
            ]
            if section.change_type == ChangeType.UNCHANGED.value and not changed_tables:
                continue
            if self._is_page_only_section(section) and not changed_tables:
                skipped_page_only += 1
                continue
            if section.change_type == ChangeType.UNCHANGED.value and changed_tables:
                # Defensive fallback for older M4 rows created before parent propagation.
                selection_reason = "CHANGED_DESCENDANT"
            else:
                selection_reason = self._selection_reason(section)
            eligible_item_ids.add(section.id)
            for table in changed_tables:
                eligible_item_ids.add(table.id)
                eligible_item_ids.update(item.id for item in numeric_by_table.get(table.id, []))
            units.extend(
                self._section_units(section, changed_tables, numeric_by_table, selection_reason)
            )

        for table in unassigned_tables:
            numeric_items = numeric_by_table.get(table.id, [])
            if table.change_type == ChangeType.UNCHANGED.value and not numeric_items:
                continue
            eligible_item_ids.add(table.id)
            eligible_item_ids.update(item.id for item in numeric_items)
            units.extend(self._table_units(table, numeric_items, section_id=None))

        drafts = self._pack_units(units)
        drafts.sort(key=lambda draft: (draft.priority, draft.packet_key))
        omitted_drafts = drafts[self.settings.analysis_max_packets :]
        drafts = drafts[: self.settings.analysis_max_packets]

        packets = [
            self._finalize(draft, sequence=index) for index, draft in enumerate(drafts, start=1)
        ]
        selected_ids = {
            item_id for packet in packets for item_id in packet.included_comparison_item_ids
        }
        omitted_item_ids = sorted(
            {
                item_id
                for draft in omitted_drafts
                for item_id in (finding.comparison_item_id for finding in draft.findings)
            },
            key=str,
        )
        return PacketBuildResult(
            packets=packets,
            coverage=PacketBuildCoverage(
                total_items=len(ordered),
                eligible_items=len(eligible_item_ids),
                selected_items=len(selected_ids),
                skipped_unchanged_items=skipped_unchanged,
                skipped_page_only_sections=skipped_page_only,
                omitted_packet_count=len(omitted_drafts),
                omitted_item_ids=omitted_item_ids,
            ),
        )

    @staticmethod
    def _numeric_children(items: Sequence[ComparisonItem]) -> dict[uuid.UUID, list[ComparisonItem]]:
        grouped: dict[uuid.UUID, list[ComparisonItem]] = defaultdict(list)
        for item in items:
            if (
                item.item_type == ComparisonItemType.NUMERIC.value
                and item.parent_item_id is not None
            ):
                grouped[item.parent_item_id].append(item)
        for values in grouped.values():
            values.sort(key=lambda item: (item.ordinal, str(item.id)))
        return grouped

    @staticmethod
    def _section_ownership(
        items: Sequence[ComparisonItem], by_id: dict[uuid.UUID, ComparisonItem]
    ) -> dict[uuid.UUID, uuid.UUID]:
        source_sections: dict[uuid.UUID, uuid.UUID] = {}
        target_sections: dict[uuid.UUID, uuid.UUID] = {}
        for item in items:
            if item.item_type != ComparisonItemType.SECTION.value:
                continue
            if item.source_section_id is not None:
                source_sections[item.source_section_id] = item.id
            if item.target_section_id is not None:
                target_sections[item.target_section_id] = item.id

        ownership: dict[uuid.UUID, uuid.UUID] = {}
        for table in items:
            if table.item_type != ComparisonItemType.TABLE.value:
                continue
            if table.parent_item_id is not None:
                parent = by_id.get(table.parent_item_id)
                if parent is not None and parent.item_type == ComparisonItemType.SECTION.value:
                    ownership[table.id] = parent.id
                    continue
            candidates = {
                section_id
                for section_id in (
                    source_sections.get(table.source_section_id)
                    if table.source_section_id is not None
                    else None,
                    target_sections.get(table.target_section_id)
                    if table.target_section_id is not None
                    else None,
                )
                if section_id is not None
            }
            if len(candidates) == 1:
                ownership[table.id] = next(iter(candidates))
        return ownership

    @staticmethod
    def _is_page_only_section(item: ComparisonItem) -> bool:
        if item.item_type != ComparisonItemType.SECTION.value:
            return False
        if item.change_type != ChangeType.MODIFIED.value:
            return False
        result = item.result or {}
        if result.get("prose_changed"):
            return False
        if result.get("child_table_or_numeric_changed"):
            return False
        structural = result.get("structural_changes")
        if not isinstance(structural, dict):
            return False
        return bool(structural.get("position_changed")) and not bool(
            structural.get("heading_changed") or structural.get("level_changed")
        )

    @staticmethod
    def _selection_reason(item: ComparisonItem) -> str:
        return {
            ChangeType.MODIFIED.value: "MODIFIED",
            ChangeType.ADDED.value: "ADDED",
            ChangeType.REMOVED.value: "REMOVED",
            ChangeType.UNRESOLVED.value: "UNRESOLVED",
        }.get(item.change_type, "CHANGED_DESCENDANT")

    def _section_units(
        self,
        section: ComparisonItem,
        tables: Sequence[ComparisonItem],
        numeric_by_table: dict[uuid.UUID, list[ComparisonItem]],
        selection_reason: str,
    ) -> list[_PacketUnit]:
        section_type = self._packet_type(section)
        units = [
            self._unit_from_items(
                primary=section,
                packet_type=section_type,
                selection_reason=selection_reason,
                items=[section],
                numeric_items=[],
                key_hint=f"section:{section.id}:core",
                priority=self._priority(section, has_numeric=bool(tables)),
            )
        ]
        for table in sorted(tables, key=lambda item: (item.ordinal, str(item.id))):
            units.extend(self._table_units(table, numeric_by_table.get(table.id, []), section.id))
        return units

    def _table_units(
        self,
        table: ComparisonItem,
        numeric_items: Sequence[ComparisonItem],
        section_id: uuid.UUID | None,
    ) -> list[_PacketUnit]:
        ordered_numeric = self._prioritize_numeric(numeric_items)
        base_evidence = self._evidence_payload(table.evidence)
        base_finding = self._finding_payload(table)
        packet_type = self._packet_type(table)
        selection_reason = self._selection_reason(table)
        priority = self._priority(table, has_numeric=bool(ordered_numeric))

        if not ordered_numeric:
            prefix = f"section:{section_id}:table:{table.id}" if section_id else f"table:{table.id}"
            return [
                self._unit_from_payloads(
                    primary_item_id=table.id,
                    packet_type=packet_type,
                    selection_reason=selection_reason,
                    findings=[base_finding],
                    evidence=base_evidence,
                    numeric_facts=[],
                    key_hint=f"{prefix}:part:1",
                    priority=priority,
                )
            ]

        prefix = f"section:{section_id}:table:{table.id}" if section_id else f"table:{table.id}"
        units: list[_PacketUnit] = []
        current_facts: list[NumericFact] = []
        current_evidence = list(base_evidence)
        part = 1

        for numeric_item in ordered_numeric:
            fact = self._numeric_fact(numeric_item, table.id)
            candidate_facts = [*current_facts, fact]
            candidate_evidence = self._merge_evidence(
                current_evidence, self._evidence_payload(numeric_item.evidence)
            )
            if current_facts and not self._within_unit_limits(
                [base_finding], candidate_evidence, candidate_facts
            ):
                units.append(
                    self._unit_from_payloads(
                        primary_item_id=table.id,
                        packet_type=packet_type,
                        selection_reason=selection_reason,
                        findings=[base_finding],
                        evidence=current_evidence,
                        numeric_facts=current_facts,
                        key_hint=f"{prefix}:part:{part}",
                        priority=priority,
                    )
                )
                part += 1
                current_facts = []
                current_evidence = list(base_evidence)
                candidate_facts = [fact]
                candidate_evidence = self._merge_evidence(
                    current_evidence, self._evidence_payload(numeric_item.evidence)
                )
            if not self._within_unit_limits([base_finding], candidate_evidence, candidate_facts):
                raise AnalysisPacketConstructionError(
                    f"Table {table.id} contains an indivisible numeric evidence group that exceeds "
                    "the configured packet limits"
                )
            current_facts = candidate_facts
            current_evidence = candidate_evidence

        if current_facts:
            units.append(
                self._unit_from_payloads(
                    primary_item_id=table.id,
                    packet_type=packet_type,
                    selection_reason=selection_reason,
                    findings=[base_finding],
                    evidence=current_evidence,
                    numeric_facts=current_facts,
                    key_hint=f"{prefix}:part:{part}",
                    priority=priority,
                )
            )
        return units

    def _unit_from_items(
        self,
        *,
        primary: ComparisonItem,
        packet_type: str,
        selection_reason: str,
        items: Sequence[ComparisonItem],
        numeric_items: Sequence[ComparisonItem],
        key_hint: str,
        priority: int,
    ) -> _PacketUnit:
        findings = [self._finding_payload(item) for item in items]
        evidence = self._merge_evidence(
            [], *(self._evidence_payload(item.evidence) for item in items)
        )
        numeric_facts = [self._numeric_fact(item, primary.id) for item in numeric_items]
        return self._unit_from_payloads(
            primary_item_id=primary.id,
            packet_type=packet_type,
            selection_reason=selection_reason,
            findings=findings,
            evidence=evidence,
            numeric_facts=numeric_facts,
            key_hint=key_hint,
            priority=priority,
        )

    def _unit_from_payloads(
        self,
        *,
        primary_item_id: uuid.UUID,
        packet_type: str,
        selection_reason: str,
        findings: Sequence[PacketFinding],
        evidence: Sequence[PacketEvidence],
        numeric_facts: Sequence[NumericFact],
        key_hint: str,
        priority: int,
    ) -> _PacketUnit:
        if not self._within_unit_limits(findings, evidence, numeric_facts):
            raise AnalysisPacketConstructionError(
                f"Analysis unit {key_hint} exceeds configured packet limits"
            )
        return _PacketUnit(
            primary_item_id=primary_item_id,
            packet_type=packet_type,
            selection_reason=selection_reason,
            findings=tuple(findings),
            evidence=tuple(evidence),
            numeric_facts=tuple(numeric_facts),
            key_hint=key_hint,
            priority=priority,
        )

    def _pack_units(self, units: Sequence[_PacketUnit]) -> list[_PacketDraft]:
        drafts: list[_PacketDraft] = []
        current: _PacketDraft | None = None
        current_section: str | None = None

        for unit in units:
            unit_section = self._section_prefix(unit.key_hint)
            if current is None or current_section != unit_section:
                if current is not None:
                    drafts.append(current)
                current = self._draft_from_unit(unit)
                current_section = unit_section
                continue
            candidate = self._merge_draft(current, unit)
            if self._within_packet_limits(candidate):
                current = candidate
            else:
                drafts.append(current)
                current = self._draft_from_unit(unit)
                current_section = unit_section

        if current is not None:
            drafts.append(current)
        return drafts

    @staticmethod
    def _section_prefix(key_hint: str) -> str:
        parts = key_hint.split(":")
        if parts[0] == "section" and len(parts) >= 2:
            return ":".join(parts[:2])
        return key_hint

    @staticmethod
    def _draft_from_unit(unit: _PacketUnit) -> _PacketDraft:
        return _PacketDraft(
            packet_key=unit.key_hint,
            packet_type=unit.packet_type,
            primary_item_id=unit.primary_item_id,
            selection_reason=unit.selection_reason,
            priority=unit.priority,
            findings=list(unit.findings),
            evidence=list(unit.evidence),
            numeric_facts=list(unit.numeric_facts),
        )

    def _merge_draft(self, draft: _PacketDraft, unit: _PacketUnit) -> _PacketDraft:
        return _PacketDraft(
            packet_key=draft.packet_key,
            packet_type=draft.packet_type,
            primary_item_id=draft.primary_item_id,
            selection_reason=draft.selection_reason,
            priority=min(draft.priority, unit.priority),
            findings=self._dedupe_findings([*draft.findings, *unit.findings]),
            evidence=self._merge_evidence(draft.evidence, unit.evidence),
            numeric_facts=self._dedupe_numeric_facts([*draft.numeric_facts, *unit.numeric_facts]),
        )

    def _within_unit_limits(
        self,
        findings: Sequence[PacketFinding],
        evidence: Sequence[PacketEvidence],
        numeric_facts: Sequence[NumericFact],
    ) -> bool:
        if len(evidence) > self.settings.analysis_packet_max_evidence:
            return False
        if len(numeric_facts) > self.settings.analysis_packet_max_numeric_changes:
            return False
        return (
            self._payload_character_count(findings, evidence, numeric_facts)
            <= self.settings.analysis_packet_max_characters
        )

    def _within_packet_limits(self, draft: _PacketDraft) -> bool:
        return self._within_unit_limits(draft.findings, draft.evidence, draft.numeric_facts)

    @staticmethod
    def _payload_character_count(
        findings: Sequence[PacketFinding],
        evidence: Sequence[PacketEvidence],
        numeric_facts: Sequence[NumericFact],
    ) -> int:
        payload = {
            "findings": [item.model_dump(mode="json") for item in findings],
            "evidence": [item.model_dump(mode="json") for item in evidence],
            "numeric_facts": [item.model_dump(mode="json") for item in numeric_facts],
        }
        return len(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False))

    def _finalize(self, draft: _PacketDraft, *, sequence: int) -> AnalysisPacket:
        findings = self._dedupe_findings(draft.findings)
        evidence = self._merge_evidence([], draft.evidence)
        numeric_facts = self._dedupe_numeric_facts(draft.numeric_facts)
        included_item_ids = self._ordered_unique_uuid(
            [finding.comparison_item_id for finding in findings]
            + [fact.comparison_item_id for fact in numeric_facts]
        )
        allowed_evidence_ids = [item.id for item in evidence]
        numeric_fact_ids = [item.numeric_fact_id for item in numeric_facts]
        character_count = self._payload_character_count(findings, evidence, numeric_facts)
        fingerprint_payload = {
            "packet_format_version": self.settings.analysis_packet_format_version,
            "selection_version": self.settings.analysis_selection_version,
            "limits": {
                "max_characters": self.settings.analysis_packet_max_characters,
                "max_evidence": self.settings.analysis_packet_max_evidence,
                "max_numeric_changes": self.settings.analysis_packet_max_numeric_changes,
            },
            "packet_key": draft.packet_key,
            "packet_type": draft.packet_type,
            "primary_comparison_item_id": str(draft.primary_item_id),
            "findings": [item.model_dump(mode="json") for item in findings],
            "evidence": [item.model_dump(mode="json") for item in evidence],
            "numeric_facts": [item.model_dump(mode="json") for item in numeric_facts],
        }
        fingerprint = hashlib.sha256(
            json.dumps(
                fingerprint_payload,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()
        return AnalysisPacket(
            packet_key=draft.packet_key,
            packet_type=draft.packet_type,  # type: ignore[arg-type]
            primary_comparison_item_id=draft.primary_item_id,
            sequence=sequence,
            priority=draft.priority,
            selection_reason=draft.selection_reason,
            findings=findings,
            evidence=evidence,
            numeric_facts=numeric_facts,
            included_comparison_item_ids=included_item_ids,
            allowed_evidence_ids=allowed_evidence_ids,
            numeric_fact_ids=numeric_fact_ids,
            coverage=PacketLocalCoverage(
                numeric_total=len(numeric_facts),
                numeric_included=len(numeric_facts),
                numeric_omitted=0,
                evidence_count=len(evidence),
                character_count=character_count,
                truncated=False,
            ),
            packet_input_fingerprint=fingerprint,
        )

    @staticmethod
    def _packet_type(item: ComparisonItem) -> str:
        if item.change_type == ChangeType.UNRESOLVED.value:
            return "UNRESOLVED"
        if item.change_type in {ChangeType.ADDED.value, ChangeType.REMOVED.value}:
            return "ADDED_REMOVED"
        if item.item_type == ComparisonItemType.SECTION.value:
            return "SECTION"
        return "TABLE_GROUP"

    @staticmethod
    def _priority(item: ComparisonItem, *, has_numeric: bool) -> int:
        if item.change_type == ChangeType.MODIFIED.value and has_numeric:
            return 10
        if item.change_type == ChangeType.MODIFIED.value:
            return 20
        if item.change_type in {ChangeType.ADDED.value, ChangeType.REMOVED.value}:
            return 30
        if item.change_type == ChangeType.UNRESOLVED.value:
            return 40
        return 50

    @staticmethod
    def _finding_payload(item: ComparisonItem) -> PacketFinding:
        evidence_ids = sorted((evidence.id for evidence in item.evidence), key=str)
        return PacketFinding(
            comparison_item_id=item.id,
            parent_comparison_item_id=item.parent_item_id,
            item_key=item.item_key,
            item_type=item.item_type,  # type: ignore[arg-type]
            change_type=item.change_type,  # type: ignore[arg-type]
            alignment_method=item.alignment_method,
            alignment_score=item.alignment_score,
            ordinal=item.ordinal,
            result=item.result,
            evidence_ids=evidence_ids,
        )

    @staticmethod
    def _evidence_payload(evidence: Iterable[ComparisonEvidence]) -> list[PacketEvidence]:
        return [
            PacketEvidence(
                id=item.id,
                comparison_item_id=item.comparison_item_id,
                side=item.side,  # type: ignore[arg-type]
                document_id=item.document_id,
                section_id=item.section_id,
                table_id=item.table_id,
                chunk_id=item.chunk_id,
                page_numbers=list(item.page_numbers),
                doc_item_refs=list(item.doc_item_refs),
                locator=dict(item.locator),
                snapshot=dict(item.snapshot),
            )
            for item in sorted(evidence, key=lambda value: (value.side, str(value.id)))
        ]

    @staticmethod
    def _numeric_fact(item: ComparisonItem, parent_table_id: uuid.UUID) -> NumericFact:
        result = item.result or {}
        required = (
            "row_key",
            "column",
            "source_raw",
            "target_raw",
            "source_value",
            "target_value",
            "absolute_delta",
        )
        missing = [key for key in required if key not in result]
        if missing:
            raise AnalysisPacketConstructionError(
                f"Numeric comparison item {item.id} is missing fields: {', '.join(missing)}"
            )
        evidence_ids = sorted((evidence.id for evidence in item.evidence), key=str)
        relative_percentage_change = (
            str(result["relative_percentage_change"])
            if result.get("relative_percentage_change") is not None
            else None
        )
        percentage_point_delta = (
            str(result["percentage_point_delta"])
            if result.get("percentage_point_delta") is not None
            else None
        )
        return NumericFact(
            numeric_fact_id=f"numeric:{item.id}",
            comparison_item_id=item.id,
            parent_table_item_id=parent_table_id,
            row_key=str(result["row_key"]),
            column=str(result["column"]),
            source_raw=result["source_raw"],
            target_raw=result["target_raw"],
            source_value=str(result["source_value"]),
            target_value=str(result["target_value"]),
            absolute_delta=str(result["absolute_delta"]),
            relative_percentage_change=relative_percentage_change,
            relative_percentage_change_display=(
                render_authoritative_numeric_value(
                    relative_percentage_change, NumericKind.PERCENT
                ).display
                if relative_percentage_change is not None
                else None
            ),
            percentage_point_delta=percentage_point_delta,
            percentage_point_delta_display=(
                render_authoritative_numeric_value(
                    percentage_point_delta, NumericKind.PERCENTAGE_POINT
                ).display
                if percentage_point_delta is not None
                else None
            ),
            numeric_presentation_policy_version=NUMERIC_PRESENTATION_POLICY_VERSION,
            reason=str(result["reason"]) if result.get("reason") is not None else None,
            evidence_ids=evidence_ids,
        )

    def _prioritize_numeric(self, items: Sequence[ComparisonItem]) -> list[ComparisonItem]:
        tiers: dict[int, list[ComparisonItem]] = defaultdict(list)
        for item in items:
            tiers[self._numeric_tier(item)].append(item)
        ordered: list[ComparisonItem] = []
        row_counts: dict[str, int] = defaultdict(int)
        column_counts: dict[str, int] = defaultdict(int)
        for tier in sorted(tiers):
            remaining = list(tiers[tier])
            while remaining:
                remaining.sort(
                    key=lambda item: (
                        row_counts[str(item.result.get("row_key", ""))],
                        column_counts[str(item.result.get("column", ""))],
                        -self._numeric_magnitude(item),
                        item.ordinal,
                        str(item.id),
                    )
                )
                selected = remaining.pop(0)
                ordered.append(selected)
                row_counts[str(selected.result.get("row_key", ""))] += 1
                column_counts[str(selected.result.get("column", ""))] += 1
        return ordered

    @staticmethod
    def _numeric_tier(item: ComparisonItem) -> int:
        result = item.result or {}
        if result.get("percentage_point_delta") is not None:
            return 0
        if result.get("relative_percentage_change") is not None:
            return 1
        if result.get("reason") == "BASELINE_ZERO":
            return 3
        if result.get("absolute_delta") is not None:
            return 2
        return 4

    @staticmethod
    def _numeric_magnitude(item: ComparisonItem) -> Decimal:
        result = item.result or {}
        for key in ("percentage_point_delta", "relative_percentage_change", "absolute_delta"):
            value = result.get(key)
            if value is None:
                continue
            try:
                return abs(Decimal(str(value)))
            except InvalidOperation:
                continue
        return Decimal(0)

    @staticmethod
    def _merge_evidence(
        base: Sequence[PacketEvidence], *groups: Iterable[PacketEvidence]
    ) -> list[PacketEvidence]:
        values = {item.id: item for item in base}
        for group in groups:
            for item in group:
                values[item.id] = item
        return sorted(values.values(), key=lambda item: (item.side, str(item.id)))

    @staticmethod
    def _dedupe_findings(items: Sequence[PacketFinding]) -> list[PacketFinding]:
        values = {item.comparison_item_id: item for item in items}
        return sorted(
            values.values(), key=lambda item: (item.ordinal, str(item.comparison_item_id))
        )

    @staticmethod
    def _dedupe_numeric_facts(items: Sequence[NumericFact]) -> list[NumericFact]:
        values = {item.numeric_fact_id: item for item in items}
        return list(values.values())

    @staticmethod
    def _ordered_unique_uuid(items: Sequence[uuid.UUID]) -> list[uuid.UUID]:
        seen: set[uuid.UUID] = set()
        result: list[uuid.UUID] = []
        for item in items:
            if item not in seen:
                seen.add(item)
                result.append(item)
        return result
