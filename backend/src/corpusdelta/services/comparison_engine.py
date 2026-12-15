import time
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from corpusdelta.core.config import Settings
from corpusdelta.models.comparison import (
    ChangeType,
    ComparisonEvidence,
    ComparisonItem,
    ComparisonItemType,
    ComparisonStatus,
)
from corpusdelta.models.document import (
    ChunkEmbedding,
    Document,
    DocumentChunk,
    DocumentSection,
    DocumentTable,
)
from corpusdelta.repositories.comparisons import ComparisonRepository
from corpusdelta.services.comparison_identity import (
    comparison_config_fingerprint,
    fingerprint,
    semantic_index_current,
)
from corpusdelta.services.temporal import (
    SectionMatch,
    align_sections,
    cosine,
    discover_row_key,
    normalized_text,
    numeric_delta,
    numeric_headers,
    numeric_row_label,
    table_similarity,
)


class DeterministicComparisonError(RuntimeError):
    pass


def comparison_advisory_key(comparison_id: uuid.UUID) -> int:
    return (comparison_id.int ^ 0x434F4D5041524553) & ((1 << 63) - 1)


def _section_evidence(
    item_id: uuid.UUID, side: str, document_id: uuid.UUID, section: DocumentSection
) -> ComparisonEvidence:
    pages = (
        list(range(section.page_start, section.page_end + 1))
        if section.page_start and section.page_end
        else []
    )
    return ComparisonEvidence(
        comparison_item_id=item_id,
        side=side,
        document_id=document_id,
        section_id=section.id,
        page_numbers=pages,
        doc_item_refs=[section.docling_ref] if section.docling_ref else [],
        locator={},
        snapshot={"heading": section.title, "text_excerpt": section.text[:1200]},
    )


def _table_evidence(
    item_id: uuid.UUID, side: str, document_id: uuid.UUID, table: DocumentTable
) -> ComparisonEvidence:
    pages = (
        list(range(table.page_start, table.page_end + 1))
        if table.page_start and table.page_end
        else []
    )
    return ComparisonEvidence(
        comparison_item_id=item_id,
        side=side,
        document_id=document_id,
        section_id=table.section_id,
        table_id=table.id,
        page_numbers=pages,
        doc_item_refs=[table.docling_ref] if table.docling_ref else [],
        locator={},
        snapshot={
            "caption": table.caption,
            "headers": table.headers,
            "row_excerpt": table.structured_data[:3],
        },
    )


class TemporalComparisonService:
    def __init__(
        self, engine: Engine, session_factory: sessionmaker[Session], settings: Settings
    ) -> None:
        self.engine = engine
        self.session_factory = session_factory
        self.settings = settings

    def process(self, comparison_id: uuid.UUID) -> None:
        key = comparison_advisory_key(comparison_id)
        with self.engine.connect() as connection:
            if not connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": key}):
                return
            try:
                self._process_locked(comparison_id)
            finally:
                connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})

    def _process_locked(self, comparison_id: uuid.UUID) -> None:
        started = time.monotonic()
        with self.session_factory.begin() as session:
            comparison = ComparisonRepository(session).get(comparison_id, for_update=True)
            if comparison is None or comparison.status == ComparisonStatus.READY.value:
                return
            if comparison.comparison_config_fingerprint != comparison_config_fingerprint(
                self.settings
            ):
                raise DeterministicComparisonError(
                    "Comparison configuration has changed. Create a new comparison."
                )
            comparison.status = ComparisonStatus.PROCESSING.value
            comparison.processing_attempt_id = comparison.processing_attempt_id or uuid.uuid4()
            comparison.started_at = comparison.started_at or datetime.now(UTC)
            comparison.completed_at = None
            comparison.error_message = None
            comparison.processing_phase = comparison.processing_phase or "SECTION_ALIGNMENT"
            phase = comparison.processing_phase

        with self.session_factory() as session:
            comparison = ComparisonRepository(session).get(comparison_id)
            if comparison is None:
                return
            source = session.get(Document, comparison.source_document_id)
            target = session.get(Document, comparison.target_document_id)
            if (
                source is None
                or target is None
                or source.status != "READY"
                or target.status != "READY"
            ):
                raise DeterministicComparisonError("Comparison documents are no longer ready")
            source_sections = list(
                session.scalars(
                    select(DocumentSection)
                    .where(DocumentSection.document_id == source.id)
                    .order_by(DocumentSection.ordinal)
                )
            )
            target_sections = list(
                session.scalars(
                    select(DocumentSection)
                    .where(DocumentSection.document_id == target.id)
                    .order_by(DocumentSection.ordinal)
                )
            )
            semantic_scores = self._semantic_scores(session, source, target)
            matches = align_sections(
                source_sections,
                target_sections,
                fuzzy_threshold=self.settings.section_fuzzy_similarity_threshold,
                ambiguity_margin=self.settings.section_alignment_ambiguity_margin,
                semantic_scores=semantic_scores,
                semantic_threshold=self.settings.section_semantic_similarity_threshold,
            )
            source_tables = list(
                session.scalars(
                    select(DocumentTable)
                    .where(DocumentTable.document_id == source.id)
                    .order_by(DocumentTable.ordinal)
                )
            )
            target_tables = list(
                session.scalars(
                    select(DocumentTable)
                    .where(DocumentTable.document_id == target.id)
                    .order_by(DocumentTable.ordinal)
                )
            )

        if phase == "SECTION_ALIGNMENT":
            with self.session_factory.begin() as session:
                session.execute(
                    delete(ComparisonItem).where(ComparisonItem.comparison_id == comparison_id)
                )
                section_items = self._section_items(comparison_id, source.id, target.id, matches)
                session.add_all(section_items)
                session.flush()
                comparison = ComparisonRepository(session).get(comparison_id, for_update=True)
                assert comparison is not None
                comparison.processing_phase = "TABLE_COMPARISON"
            phase = "TABLE_COMPARISON"

        if phase == "TABLE_COMPARISON":
            with self.session_factory.begin() as session:
                persisted_sections = list(
                    session.scalars(
                        select(ComparisonItem).where(
                            ComparisonItem.comparison_id == comparison_id,
                            ComparisonItem.item_type == ComparisonItemType.SECTION.value,
                        )
                    )
                )
                session.execute(
                    delete(ComparisonItem).where(
                        ComparisonItem.comparison_id == comparison_id,
                        ComparisonItem.item_type.in_(["TABLE", "NUMERIC"]),
                    )
                )
                table_items = self._table_items(
                    comparison_id,
                    source.id,
                    target.id,
                    source_tables,
                    target_tables,
                    persisted_sections,
                )
                session.add_all(table_items)
                self._propagate_table_changes(persisted_sections, table_items)
                comparison = ComparisonRepository(session).get(comparison_id, for_update=True)
                assert comparison is not None
                comparison.processing_phase = "CONTENT_COMPARISON"
            phase = "CONTENT_COMPARISON"

        if phase == "CONTENT_COMPARISON":
            with self.session_factory.begin() as session:
                comparison = ComparisonRepository(session).get(comparison_id, for_update=True)
                assert comparison is not None
                comparison.processing_phase = "SUMMARY"

        with self.session_factory.begin() as session:
            comparison = ComparisonRepository(session).get(comparison_id, for_update=True)
            assert comparison is not None
            items = list(
                session.scalars(
                    select(ComparisonItem).where(ComparisonItem.comparison_id == comparison_id)
                )
            )
            comparison.summary = self._summary(items, len(source_sections), len(target_sections))
            comparison.metrics = {
                "duration_seconds": round(time.monotonic() - started, 4),
                "section_candidates": len(source_sections) * len(target_sections),
                "semantic_fallback_used": any(
                    item.alignment_method == "SEMANTIC" for item in items
                ),
                "item_count": len(items),
            }
            comparison.status = ComparisonStatus.READY.value
            comparison.processing_phase = None
            comparison.completed_at = datetime.now(UTC)

    def _semantic_scores(
        self, session: Session, source: Document, target: Document
    ) -> dict[tuple[uuid.UUID, uuid.UUID], float] | None:
        if not (
            semantic_index_current(session, source, self.settings)
            and semantic_index_current(session, target, self.settings)
        ):
            return None
        vectors: dict[uuid.UUID, list[list[float]]] = defaultdict(list)
        rows = session.execute(
            select(DocumentChunk.section_id, ChunkEmbedding.embedding)
            .join(ChunkEmbedding, ChunkEmbedding.chunk_id == DocumentChunk.id)
            .where(DocumentChunk.document_id.in_([source.id, target.id]))
        )
        for section_id, vector in rows:
            if section_id is not None:
                vectors[section_id].append([float(value) for value in vector])

        def mean(values: list[list[float]]) -> list[float]:
            return [sum(column) / len(values) for column in zip(*values, strict=True)]

        source_ids = list(
            session.scalars(
                select(DocumentSection.id).where(DocumentSection.document_id == source.id)
            )
        )
        target_ids = list(
            session.scalars(
                select(DocumentSection.id).where(DocumentSection.document_id == target.id)
            )
        )
        return {
            (source_id, target_id): cosine(mean(vectors[source_id]), mean(vectors[target_id]))
            for source_id in source_ids
            for target_id in target_ids
            if vectors[source_id] and vectors[target_id]
        }

    def _section_items(
        self,
        comparison_id: uuid.UUID,
        source_document_id: uuid.UUID,
        target_document_id: uuid.UUID,
        matches: list[SectionMatch],
    ) -> list[ComparisonItem]:
        items: list[ComparisonItem] = []
        for ordinal, match in enumerate(matches):
            source = match.source.section if match.source else None
            target = match.target.section if match.target else None
            if source and target:
                assert match.source is not None and match.target is not None
                prose_changed = normalized_text(source.text) != normalized_text(target.text)
                structural_changes = {
                    "heading_changed": normalized_text(source.title)
                    != normalized_text(target.title),
                    "level_changed": source.level != target.level,
                    "position_changed": abs(match.source.position - match.target.position)
                    >= self.settings.section_position_change_threshold,
                }
                change = (
                    ChangeType.MODIFIED.value
                    if prose_changed or any(structural_changes.values())
                    else ChangeType.UNCHANGED.value
                )
                result = {
                    "schema_version": 1,
                    "source_path": list(match.source.path),
                    "target_path": list(match.target.path),
                    "structural_changes": structural_changes,
                    "prose_changed": prose_changed,
                    "lexical_similarity": SequenceMatcher(
                        None, normalized_text(source.text), normalized_text(target.text)
                    ).ratio(),
                }
            else:
                change = match.change_type
                result = {
                    "schema_version": 1,
                    "candidates": [
                        {"section_id": str(candidate), "score": score}
                        for candidate, score in match.candidates
                    ],
                }
            source_id = source.id if source else None
            target_id = target.id if target else None
            item = ComparisonItem(
                comparison_id=comparison_id,
                item_key=f"section:{source_id or 'none'}:{target_id or 'none'}",
                item_type=ComparisonItemType.SECTION.value,
                source_section_id=source_id,
                target_section_id=target_id,
                alignment_method=match.method,
                alignment_score=match.score,
                change_type=change,
                result=result,
                ordinal=ordinal,
            )
            if source:
                item.evidence.append(
                    _section_evidence(item.id, "SOURCE", source_document_id, source)
                )
            if target:
                item.evidence.append(
                    _section_evidence(item.id, "TARGET", target_document_id, target)
                )
            items.append(item)
        return items

    def _table_items(
        self,
        comparison_id: uuid.UUID,
        source_document_id: uuid.UUID,
        target_document_id: uuid.UUID,
        source_tables: list[DocumentTable],
        target_tables: list[DocumentTable],
        section_items: list[ComparisonItem],
    ) -> list[ComparisonItem]:
        result: list[ComparisonItem] = []
        ordinal = len(section_items)
        used_target: set[uuid.UUID] = set()
        section_parent = {
            (item.source_section_id, item.target_section_id): item for item in section_items
        }
        for source in source_tables:
            compatible_candidates = [
                (target, *table_similarity(source, target))
                for target in target_tables
                if target.id not in used_target
                and (
                    (source.section_id, target.section_id) in section_parent
                    or (source.section_id is None and target.section_id is None)
                )
            ]
            compatible_candidates.sort(key=lambda value: (-value[1], str(value[0].id)))
            candidates = compatible_candidates
            if not candidates or candidates[0][1] < self.settings.table_header_similarity_threshold:
                candidates = [
                    (target, *table_similarity(source, target))
                    for target in target_tables
                    if target.id not in used_target
                ]
            candidates.sort(key=lambda value: (-value[1], str(value[0].id)))
            if not candidates or candidates[0][1] < self.settings.table_header_similarity_threshold:
                item = self._single_table_item(
                    comparison_id, source_document_id, source, "SOURCE", ordinal
                )
                result.append(item)
                ordinal += 1
                continue
            target, score, method = candidates[0]
            if (
                len(candidates) > 1
                and score - candidates[1][1] < self.settings.section_alignment_ambiguity_margin
            ):
                item = self._single_table_item(
                    comparison_id, source_document_id, source, "SOURCE", ordinal, unresolved=True
                )
                result.append(item)
                ordinal += 1
                continue
            used_target.add(target.id)
            parent = section_parent.get((source.section_id, target.section_id))
            table_item, numeric_items = self._matched_table_item(
                comparison_id,
                source_document_id,
                target_document_id,
                source,
                target,
                method,
                score,
                ordinal,
                parent.id if parent else None,
            )
            result.append(table_item)
            result.extend(numeric_items)
            ordinal += 1 + len(numeric_items)
        for target in target_tables:
            if target.id not in used_target:
                result.append(
                    self._single_table_item(
                        comparison_id, target_document_id, target, "TARGET", ordinal
                    )
                )
                ordinal += 1
        return result

    def _single_table_item(
        self,
        comparison_id: uuid.UUID,
        document_id: uuid.UUID,
        table: DocumentTable,
        side: str,
        ordinal: int,
        *,
        unresolved: bool = False,
    ) -> ComparisonItem:
        source = table if side == "SOURCE" else None
        target = table if side == "TARGET" else None
        item = ComparisonItem(
            comparison_id=comparison_id,
            item_key=f"table:{source.id if source else 'none'}:{target.id if target else 'none'}",
            item_type=ComparisonItemType.TABLE.value,
            source_section_id=source.section_id if source else None,
            target_section_id=target.section_id if target else None,
            source_table_id=source.id if source else None,
            target_table_id=target.id if target else None,
            alignment_method="AMBIGUOUS" if unresolved else "UNMATCHED",
            change_type=(
                ChangeType.UNRESOLVED.value
                if unresolved
                else ChangeType.REMOVED.value
                if source
                else ChangeType.ADDED.value
            ),
            result={"schema_version": 1, "caption": table.caption, "headers": table.headers},
            ordinal=ordinal,
        )
        item.evidence.append(_table_evidence(item.id, side, document_id, table))
        return item

    def _matched_table_item(
        self,
        comparison_id: uuid.UUID,
        source_document_id: uuid.UUID,
        target_document_id: uuid.UUID,
        source: DocumentTable,
        target: DocumentTable,
        method: str,
        score: float,
        ordinal: int,
        parent_item_id: uuid.UUID | None,
    ) -> tuple[ComparisonItem, list[ComparisonItem]]:
        source_headers = numeric_headers(source)
        target_headers = numeric_headers(target)
        source_counts = Counter(source_headers)
        target_counts = Counter(target_headers)
        target_by_header = {header: index for index, header in enumerate(target_headers)}
        column_pairs = [
            (index, target_by_header[header])
            for index, header in enumerate(source_headers)
            if source_counts[header] == target_counts[header] == 1
        ]
        ambiguous_headers = {
            header
            for counts in (source_counts, target_counts)
            for header, count in counts.items()
            if count > 1
        }
        added_columns = [header for header in target_headers if header not in source_headers]
        removed_columns = [header for header in source_headers if header not in target_headers]
        row_key = discover_row_key(source.structured_data, target.structured_data, column_pairs)
        table_item_id = uuid.uuid4()
        numeric_items: list[ComparisonItem] = []
        unidentified_source_rows: list[int] = []
        unidentified_target_rows: list[int] = []
        numeric_changes = 0
        if row_key:
            source_key_index, target_key_index = row_key
            target_rows = {}
            for target_row_index, row in enumerate(target.structured_data):
                key = (
                    numeric_row_label(row[target_key_index]) if target_key_index < len(row) else ""
                )
                if key:
                    target_rows[key] = (target_row_index, row)
                else:
                    unidentified_target_rows.append(target_row_index)
            for source_row_index, source_row in enumerate(source.structured_data):
                key = (
                    numeric_row_label(source_row[source_key_index])
                    if source_key_index < len(source_row)
                    else ""
                )
                if not key:
                    unidentified_source_rows.append(source_row_index)
                    continue
                target_entry = target_rows.get(key)
                if target_entry is None:
                    continue
                target_row_index, target_row = target_entry
                for source_column, target_column in column_pairs:
                    if source_column == source_key_index:
                        continue
                    if source_column >= len(source_row) or target_column >= len(target_row):
                        continue
                    delta = numeric_delta(source_row[source_column], target_row[target_column])
                    if not delta["comparable"] or delta.get("absolute_delta") == "0":
                        continue
                    numeric_changes += 1
                    cell_identity = fingerprint(
                        {
                            "source": [str(source.id), source_row_index, source_column],
                            "target": [str(target.id), target_row_index, target_column],
                        }
                    )
                    numeric = ComparisonItem(
                        comparison_id=comparison_id,
                        parent_item_id=table_item_id,
                        item_key=f"numeric:{cell_identity}",
                        item_type=ComparisonItemType.NUMERIC.value,
                        source_section_id=source.section_id,
                        target_section_id=target.section_id,
                        source_table_id=source.id,
                        target_table_id=target.id,
                        alignment_method="ROW_COLUMN_KEY",
                        alignment_score=1.0,
                        change_type=ChangeType.MODIFIED.value,
                        result={
                            "schema_version": 1,
                            "row_key": key,
                            "column": source_headers[source_column],
                            **delta,
                        },
                        ordinal=ordinal + 1 + len(numeric_items),
                    )
                    numeric.evidence.extend(
                        [
                            ComparisonEvidence(
                                comparison_item_id=numeric.id,
                                side="SOURCE",
                                document_id=source_document_id,
                                section_id=source.section_id,
                                table_id=source.id,
                                page_numbers=[source.page_start] if source.page_start else [],
                                doc_item_refs=[source.docling_ref] if source.docling_ref else [],
                                locator={
                                    "row_key": key,
                                    "column": source_headers[source_column],
                                    "row_index": source_row_index,
                                    "column_index": source_column,
                                },
                                snapshot={
                                    "raw_value": source_row[source_column],
                                    "row_key": key,
                                    "column": source_headers[source_column],
                                },
                            ),
                            ComparisonEvidence(
                                comparison_item_id=numeric.id,
                                side="TARGET",
                                document_id=target_document_id,
                                section_id=target.section_id,
                                table_id=target.id,
                                page_numbers=[target.page_start] if target.page_start else [],
                                doc_item_refs=[target.docling_ref] if target.docling_ref else [],
                                locator={
                                    "row_key": key,
                                    "column": target_headers[target_column],
                                    "row_index": target_row_index,
                                    "column_index": target_column,
                                },
                                snapshot={
                                    "raw_value": target_row[target_column],
                                    "row_key": key,
                                    "column": target_headers[target_column],
                                },
                            ),
                        ]
                    )
                    numeric_items.append(numeric)
        row_count_changed = len(source.structured_data) != len(target.structured_data)
        value_data_changed = source.structured_data != target.structured_data
        changed = bool(
            added_columns
            or removed_columns
            or numeric_changes
            or row_count_changed
            or value_data_changed
        )
        table_item = ComparisonItem(
            id=table_item_id,
            comparison_id=comparison_id,
            parent_item_id=parent_item_id,
            item_key=f"table:{source.id}:{target.id}",
            item_type=ComparisonItemType.TABLE.value,
            source_section_id=source.section_id,
            target_section_id=target.section_id,
            source_table_id=source.id,
            target_table_id=target.id,
            alignment_method=method,
            alignment_score=score,
            change_type=ChangeType.MODIFIED.value if changed else ChangeType.UNCHANGED.value,
            result={
                "schema_version": 1,
                "source_headers": source_headers,
                "target_headers": target_headers,
                "added_columns": added_columns,
                "removed_columns": removed_columns,
                "row_key_columns": list(row_key) if row_key else None,
                "ambiguous_numeric_columns": {
                    "source": [
                        i for i, header in enumerate(source_headers) if header in ambiguous_headers
                    ],
                    "target": [
                        i for i, header in enumerate(target_headers) if header in ambiguous_headers
                    ],
                },
                "unidentified_numeric_rows": {
                    "source": unidentified_source_rows,
                    "target": unidentified_target_rows,
                },
                "numeric_row_key_unavailable": row_key is None,
                "source_row_count": len(source.structured_data),
                "target_row_count": len(target.structured_data),
                "row_count_changed": row_count_changed,
                "value_data_changed": value_data_changed,
                "numeric_changes": numeric_changes,
            },
            ordinal=ordinal,
        )
        table_item.evidence.extend(
            [
                _table_evidence(table_item.id, "SOURCE", source_document_id, source),
                _table_evidence(table_item.id, "TARGET", target_document_id, target),
            ]
        )
        return table_item, numeric_items

    @staticmethod
    def _propagate_table_changes(
        section_items: list[ComparisonItem], table_items: list[ComparisonItem]
    ) -> None:
        changed_pairs = {
            (item.source_section_id, item.target_section_id)
            for item in table_items
            if item.change_type != ChangeType.UNCHANGED.value
        }
        for section in section_items:
            if (section.source_section_id, section.target_section_id) in changed_pairs:
                section.change_type = ChangeType.MODIFIED.value
                section.result = {**section.result, "child_table_or_numeric_changed": True}

    @staticmethod
    def _summary(
        items: list[ComparisonItem], source_sections: int, target_sections: int
    ) -> dict[str, Any]:
        section_counts = Counter(
            item.change_type for item in items if item.item_type == ComparisonItemType.SECTION.value
        )
        table_counts = Counter(
            item.change_type for item in items if item.item_type == ComparisonItemType.TABLE.value
        )
        return {
            "sections_source": source_sections,
            "sections_target": target_sections,
            "sections": dict(section_counts),
            "tables": dict(table_counts),
            "numeric_changes": sum(
                item.item_type == ComparisonItemType.NUMERIC.value for item in items
            ),
            "columns_added": sum(
                len(item.result.get("added_columns", []))
                for item in items
                if item.item_type == ComparisonItemType.TABLE.value
            ),
            "columns_removed": sum(
                len(item.result.get("removed_columns", []))
                for item in items
                if item.item_type == ComparisonItemType.TABLE.value
            ),
            "rows_added": sum(
                max(
                    0,
                    int(item.result.get("target_row_count", 0))
                    - int(item.result.get("source_row_count", 0)),
                )
                for item in items
                if item.item_type == ComparisonItemType.TABLE.value
            ),
            "rows_removed": sum(
                max(
                    0,
                    int(item.result.get("source_row_count", 0))
                    - int(item.result.get("target_row_count", 0)),
                )
                for item in items
                if item.item_type == ComparisonItemType.TABLE.value
            ),
            "alignment_methods": dict(Counter(item.alignment_method for item in items)),
        }
