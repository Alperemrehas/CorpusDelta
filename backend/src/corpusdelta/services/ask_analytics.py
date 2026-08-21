import json
import re
import uuid
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.orm import Session

from corpusdelta.core.config import Settings
from corpusdelta.models.comparison import Comparison, ComparisonEvidence, ComparisonItem
from corpusdelta.models.document import Document, DocumentTable
from corpusdelta.schemas.ask import (
    AskAnalysisCoverage,
    AskAnalysisEvidenceReference,
    AskAnalyticalRow,
    AskCitation,
    AskDeterministicFact,
    AskKeyChange,
    AskMetricCell,
    AskMetricCellState,
    AskNumericTableAnalysis,
    AskTableProjection,
)
from corpusdelta.services.interpretation_numeric_policy import (
    NumericKind,
    render_authoritative_numeric_value,
)
from corpusdelta.services.temporal import normalized_text, parse_numeric

_WORDS = re.compile(r"[a-z0-9]+", re.IGNORECASE)


@dataclass(frozen=True)
class AskAnalyticalProjectionResult:
    analysis: AskNumericTableAnalysis
    citations: list[AskCitation]
    facts: list[AskDeterministicFact]


def _tokens(value: str) -> list[str]:
    return [token.casefold() for token in _WORDS.findall(value)]


def _compatible(left: str, right: str) -> bool:
    return left == right or (
        min(len(left), len(right)) >= 5 and (left.startswith(right) or right.startswith(left))
    )


def _phrase_position(question_tokens: list[str], label: str) -> int | None:
    label_tokens = _tokens(label)
    if not label_tokens:
        return None
    for start in range(len(question_tokens) - len(label_tokens) + 1):
        if all(
            _compatible(label_token, question_tokens[start + offset])
            for offset, label_token in enumerate(label_tokens)
        ):
            return start
    return None


def _requested_phrases(question: str) -> list[str]:
    match = re.search(r"\bcompare\s+(.+?)(?:\.|$)", question, re.IGNORECASE)
    if not match:
        return []
    values = [
        normalized_text(value.strip(" ,:;"))
        for value in re.split(r",|\band\b", match.group(1), flags=re.IGNORECASE)
        if value.strip(" ,:;")
    ]
    command_words = {"cite", "describe", "explain", "highlight", "show", "summarize"}
    return [
        value for value in values if not _tokens(value) or _tokens(value)[0] not in command_words
    ]


def _requested_metrics(question: str, headers: list[str]) -> list[str]:
    question_tokens = _tokens(question)
    header_positions = {
        header: position
        for header in headers
        if (position := _phrase_position(question_tokens, header)) is not None
    }
    explicit = _requested_phrases(question)
    if explicit:
        result: list[str] = []
        for phrase in explicit:
            phrase_tokens = _tokens(phrase)
            exact = next((header for header in headers if normalized_text(header) == phrase), None)
            matches = [
                header
                for header in headers
                if _phrase_position(phrase_tokens, header) is not None
                or _phrase_position(_tokens(header), phrase) is not None
            ]
            selected = exact or max(matches, key=lambda value: len(_tokens(value)), default=phrase)
            if selected not in result:
                result.append(selected)
        return result
    return [
        header
        for header, _position in sorted(
            header_positions.items(), key=lambda value: (value[1], -len(_tokens(value[0])))
        )
    ]


def _raw_rows(table: DocumentTable, key_index: int) -> dict[str, tuple[str, list[Any]]]:
    result: dict[str, tuple[str, list[Any]]] = {}
    for raw_row in table.structured_data:
        row = (
            list(raw_row)
            if isinstance(raw_row, list)
            else list(raw_row.values())
            if isinstance(raw_row, dict)
            else []
        )
        if key_index >= len(row):
            continue
        display = str(row[key_index]).strip()
        key = normalized_text(display)
        if key and key not in result:
            result[key] = (display, row)
    return result


def _signed(value: str) -> str:
    try:
        parsed = Decimal(value)
    except InvalidOperation:
        return value
    return f"+{value}" if parsed > 0 else value


def _evidence_reference(evidence: ComparisonEvidence) -> AskAnalysisEvidenceReference:
    return AskAnalysisEvidenceReference(
        evidence_id=evidence.id,
        side=evidence.side,
        document_id=evidence.document_id,
        page_numbers=list(evidence.page_numbers),
    )


class AskAnalyticsService:
    """Build query-specific views over existing M4 authority without creating authority."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def project(
        self,
        session: Session,
        *,
        question: str,
        comparison: Comparison,
        items: list[ComparisonItem],
        documents: dict[uuid.UUID, Document],
        source_year: int,
        target_year: int,
    ) -> AskAnalyticalProjectionResult | None:
        table_items = [
            item
            for item in items
            if item.item_type == "TABLE"
            and item.source_table_id
            and item.target_table_id
            and item.result.get("row_key_columns")
        ]
        if not table_items:
            return None
        all_headers = list(
            dict.fromkeys(
                str(header)
                for item in table_items
                for header in [
                    *item.result.get("source_headers", []),
                    *item.result.get("target_headers", []),
                ]
            )
        )
        requested = _requested_metrics(question, all_headers)
        if not requested:
            return None

        scored: list[tuple[int, ComparisonItem, list[str]]] = []
        question_tokens = _tokens(question)
        for item in table_items:
            headers = list(
                dict.fromkeys(
                    [
                        *[str(value) for value in item.result.get("source_headers", [])],
                        *[str(value) for value in item.result.get("target_headers", [])],
                    ]
                )
            )
            matched = [
                metric
                for metric in requested
                if any(
                    _phrase_position(_tokens(metric), header) is not None
                    or _phrase_position(_tokens(header), metric) is not None
                    for header in headers
                )
            ]
            row_indexes = item.result.get("row_key_columns") or []
            dimension = (
                headers[int(row_indexes[0])]
                if row_indexes and int(row_indexes[0]) < len(headers)
                else ""
            )
            dimension_score = 1 if _phrase_position(question_tokens, dimension) is not None else 0
            scored.append((len(matched) * 10 + dimension_score, item, matched))
        best = max((score for score, _item, _matched in scored), default=0)
        selected_tables = [
            (item, matched) for score, item, matched in scored if score == best and best > 0
        ]
        if not selected_tables:
            return None

        numeric_by_parent: dict[uuid.UUID, list[ComparisonItem]] = defaultdict(list)
        for item in items:
            if item.item_type == "NUMERIC" and item.parent_item_id:
                numeric_by_parent[item.parent_item_id].append(item)

        projections: list[AskTableProjection] = []
        citations: dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID], tuple[int, AskCitation]] = {}
        facts: list[AskDeterministicFact] = []
        remaining_rows = self.settings.ask_max_analysis_rows
        for table_item, _matched in selected_tables:
            projection, table_citations, table_facts = self._project_table(
                session,
                question=question,
                comparison=comparison,
                table_item=table_item,
                numeric_items=numeric_by_parent.get(table_item.id, []),
                requested_metrics=requested,
                documents=documents,
                row_limit=max(remaining_rows, 0),
                source_year=source_year,
                target_year=target_year,
            )
            projections.append(projection)
            remaining_rows -= projection.coverage.returned_rows
            for ordinal, citation in table_citations:
                assert (
                    citation.comparison_id and citation.comparison_item_id and citation.evidence_id
                )
                citations[
                    (citation.comparison_id, citation.comparison_item_id, citation.evidence_id)
                ] = (ordinal, citation)
            facts.extend(table_facts)

        ordered_citations = [
            value
            for _ordinal, value in sorted(
                citations.values(),
                key=lambda pair: (
                    pair[0],
                    0
                    if pair[1].structured_data and pair[1].structured_data.get("side") == "SOURCE"
                    else 1,
                    str(pair[1].evidence_id),
                ),
            )
        ]
        return AskAnalyticalProjectionResult(
            analysis=AskNumericTableAnalysis(
                comparison_id=comparison.id,
                source_document_id=comparison.source_document_id,
                target_document_id=comparison.target_document_id,
                source_year=source_year,
                target_year=target_year,
                tables=projections,
            ),
            citations=ordered_citations,
            facts=facts,
        )

    def _project_table(
        self,
        session: Session,
        *,
        question: str,
        comparison: Comparison,
        table_item: ComparisonItem,
        numeric_items: list[ComparisonItem],
        requested_metrics: list[str],
        documents: dict[uuid.UUID, Document],
        row_limit: int,
        source_year: int,
        target_year: int,
    ) -> tuple[AskTableProjection, list[tuple[int, AskCitation]], list[AskDeterministicFact]]:
        assert table_item.source_table_id and table_item.target_table_id
        source_table = session.get(DocumentTable, table_item.source_table_id)
        target_table = session.get(DocumentTable, table_item.target_table_id)
        if source_table is None or target_table is None:
            raise ValueError("An M4 table projection references unavailable persisted tables")
        row_indexes = [int(value) for value in table_item.result["row_key_columns"]]
        source_key_index, target_key_index = row_indexes
        source_headers = [str(value) for value in table_item.result.get("source_headers", [])]
        target_headers = [str(value) for value in table_item.result.get("target_headers", [])]
        source_rows = _raw_rows(source_table, source_key_index)
        target_rows = _raw_rows(target_table, target_key_index)
        population = sorted(set(source_rows) | set(target_rows))
        scoped = [
            key
            for key in population
            if re.search(rf"(?<!\w){re.escape(key)}(?!\w)", normalized_text(question))
        ]
        if scoped:
            population = scoped
        numeric_index = {
            (
                normalized_text(str(item.result.get("row_key", ""))),
                normalized_text(str(item.result.get("column", ""))),
            ): item
            for item in numeric_items
        }
        available = [
            metric
            for metric in requested_metrics
            if any((row, normalized_text(metric)) in numeric_index for row in population)
        ]
        unavailable = [metric for metric in requested_metrics if metric not in available]
        all_rows: list[AskAnalyticalRow] = []
        citations: list[tuple[int, AskCitation]] = []
        facts: list[AskDeterministicFact] = []
        authoritative = 0
        unavailable_count = 0
        changes_by_metric: dict[str, list[tuple[Decimal, str, AskMetricCell]]] = defaultdict(list)
        increases: dict[str, int] = defaultdict(int)
        decreases: dict[str, int] = defaultdict(int)
        source_header_index = {
            normalized_text(value): index for index, value in enumerate(source_headers)
        }
        target_header_index = {
            normalized_text(value): index for index, value in enumerate(target_headers)
        }
        table_evidence = sorted(table_item.evidence, key=lambda value: (value.side, str(value.id)))

        for key in population:
            source_entry = source_rows.get(key)
            target_entry = target_rows.get(key)
            display = source_entry[0] if source_entry else target_entry[0] if target_entry else key
            cells: list[AskMetricCell] = []
            for metric in requested_metrics:
                normalized_metric = normalized_text(metric)
                item = numeric_index.get((key, normalized_metric))
                source_index = source_header_index.get(normalized_metric)
                target_index = target_header_index.get(normalized_metric)
                source_raw = self._raw_cell(source_entry, source_index)
                target_raw = self._raw_cell(target_entry, target_index)
                if item is not None:
                    cell = self._authoritative_cell(item, key, metric)
                    authoritative += 1
                    delta = Decimal(str(cell.absolute_delta))
                    if delta > 0:
                        increases[metric] += 1
                    elif delta < 0:
                        decreases[metric] += 1
                    changes_by_metric[metric].append((abs(delta), key, cell))
                    item_citations = self._citations(item, documents)
                    citations.extend((item.ordinal, citation) for citation in item_citations)
                    facts.append(
                        AskDeterministicFact(
                            fact_id=cell.fact_id,
                            fact_type="PAIRWISE_NUMERIC_CHANGE",
                            statement=(
                                f"{display} · {metric}: {source_year} value {cell.source_value}; "
                                f"{target_year} value {cell.target_value}; absolute change "
                                f"{cell.absolute_delta_display}"
                                + (
                                    f"; relative change {cell.relative_percentage_change_display}"
                                    if cell.relative_percentage_change_display
                                    else ""
                                )
                                + "."
                            ),
                            value=cell.absolute_delta,
                            unit=cell.numeric_kind,
                            citation_ids=[citation.citation_id for citation in item_citations],
                        )
                    )
                else:
                    state = self._missing_state(
                        source_entry,
                        target_entry,
                        source_index,
                        target_index,
                        source_raw,
                        target_raw,
                    )
                    unavailable_count += 1
                    cell = AskMetricCell(
                        fact_id=f"table:{table_item.id}:{key}:{normalized_metric}",
                        state=state,
                        normalized_row_key=key,
                        metric=metric,
                        source_raw=source_raw,
                        target_raw=target_raw,
                        comparison_item_id=table_item.id,
                        evidence=[_evidence_reference(value) for value in table_evidence],
                    )
                    citations.extend(
                        (table_item.ordinal, citation)
                        for citation in self._citations(table_item, documents)
                    )
                cells.append(cell)
            all_rows.append(
                AskAnalyticalRow(normalized_key=key, display_label=display, metrics=cells)
            )

        key_changes: list[AskKeyChange] = []
        for metric in requested_metrics:
            ranked = sorted(
                changes_by_metric.get(metric, []), key=lambda value: (-value[0], value[1])
            )
            for _magnitude, key, cell in ranked[
                : self.settings.ask_max_analysis_key_changes_per_metric
            ]:
                assert (
                    cell.comparison_item_id and cell.absolute_delta and cell.absolute_delta_display
                )
                row = next(value for value in all_rows if value.normalized_key == key)
                key_changes.append(
                    AskKeyChange(
                        fact_id=cell.fact_id,
                        metric=metric,
                        normalized_row_key=key,
                        display_label=row.display_label,
                        absolute_delta=cell.absolute_delta,
                        absolute_delta_display=cell.absolute_delta_display,
                        comparison_item_id=cell.comparison_item_id,
                    )
                )
        total_rows = len(population)
        rows = all_rows[:row_limit]
        returned_rows = len(rows)
        projection = AskTableProjection(
            table_item_id=table_item.id,
            source_table_id=source_table.id,
            target_table_id=target_table.id,
            dimension_labels=[source_headers[source_key_index]],
            requested_metrics=requested_metrics,
            available_metrics=available,
            unavailable_metrics=unavailable,
            coverage=AskAnalysisCoverage(
                total_rows=total_rows,
                returned_rows=returned_rows,
                omitted_rows=total_rows - returned_rows,
                truncated=returned_rows < total_rows,
                authoritative_cells=authoritative,
                unavailable_cells=unavailable_count,
                increase_counts=dict(increases),
                decrease_counts=dict(decreases),
            ),
            rows=rows,
            key_changes=key_changes,
        )
        visible_fact_ids = {cell.fact_id for row in rows for cell in row.metrics} | {
            change.fact_id for change in key_changes
        }
        visible_item_ids = {
            cell.comparison_item_id
            for row in rows
            for cell in row.metrics
            if cell.comparison_item_id is not None
        } | {change.comparison_item_id for change in key_changes}
        return (
            projection,
            [
                (ordinal, citation)
                for ordinal, citation in citations
                if citation.comparison_item_id in visible_item_ids
            ],
            [fact for fact in facts if fact.fact_id in visible_fact_ids],
        )

    @staticmethod
    def _raw_cell(entry: tuple[str, list[Any]] | None, index: int | None) -> Any:
        if entry is None or index is None or index >= len(entry[1]):
            return None
        return entry[1][index]

    @staticmethod
    def _missing_state(
        source_entry: tuple[str, list[Any]] | None,
        target_entry: tuple[str, list[Any]] | None,
        source_index: int | None,
        target_index: int | None,
        source_raw: Any,
        target_raw: Any,
    ) -> AskMetricCellState:
        if source_index is None or target_index is None:
            return AskMetricCellState.METRIC_NOT_AVAILABLE
        if source_entry is None or target_entry is None:
            return AskMetricCellState.MISSING_ROW
        if source_raw is None or (isinstance(source_raw, str) and not source_raw.strip()):
            return AskMetricCellState.BLANK_SOURCE
        if target_raw is None or (isinstance(target_raw, str) and not target_raw.strip()):
            return AskMetricCellState.BLANK_TARGET
        return AskMetricCellState.NO_M4_NUMERIC_ITEM

    @staticmethod
    def _authoritative_cell(item: ComparisonItem, row_key: str, metric: str) -> AskMetricCell:
        result = item.result
        relative = (
            str(result["relative_percentage_change"])
            if result.get("relative_percentage_change") is not None
            else None
        )
        point_delta = (
            str(result["percentage_point_delta"])
            if result.get("percentage_point_delta") is not None
            else None
        )
        source_numeric = parse_numeric(result.get("source_raw"))
        kind = "PERCENT" if source_numeric.is_percentage else "NUMBER"
        evidence = sorted(item.evidence, key=lambda value: (value.side, str(value.id)))
        absolute = str(result["absolute_delta"])
        return AskMetricCell(
            fact_id=f"numeric:{item.id}",
            state=AskMetricCellState.AUTHORITATIVE_CHANGE,
            normalized_row_key=row_key,
            metric=metric,
            source_raw=result.get("source_raw"),
            target_raw=result.get("target_raw"),
            source_value=str(result["source_value"]),
            target_value=str(result["target_value"]),
            absolute_delta=absolute,
            absolute_delta_display=_signed(absolute),
            relative_percentage_change=relative,
            relative_percentage_change_display=(
                render_authoritative_numeric_value(relative, NumericKind.PERCENT).display
                if relative is not None
                else None
            ),
            percentage_point_delta=point_delta,
            percentage_point_delta_display=(
                render_authoritative_numeric_value(
                    point_delta, NumericKind.PERCENTAGE_POINT
                ).display
                if point_delta is not None
                else None
            ),
            numeric_kind=kind,
            comparison_item_id=item.id,
            evidence=[_evidence_reference(value) for value in evidence],
        )

    @staticmethod
    def _citations(item: ComparisonItem, documents: dict[uuid.UUID, Document]) -> list[AskCitation]:
        result: list[AskCitation] = []
        for evidence in sorted(item.evidence, key=lambda value: (value.side, str(value.id))):
            document = documents.get(evidence.document_id)
            excerpt = next(
                (
                    str(evidence.snapshot[key])
                    for key in (
                        "text_excerpt",
                        "relevant_excerpt",
                        "raw_value",
                        "caption",
                        "heading",
                    )
                    if evidence.snapshot.get(key) not in (None, "")
                ),
                json.dumps(evidence.snapshot, sort_keys=True, default=str),
            )
            result.append(
                AskCitation(
                    citation_id=f"m4:{evidence.id}",
                    authority_type="M4_ANALYTICAL_EVIDENCE",
                    document_id=evidence.document_id,
                    document_title=document.title if document else None,
                    year=document.year if document else None,
                    page_numbers=list(evidence.page_numbers),
                    excerpt=excerpt[:1800],
                    table_id=evidence.table_id,
                    comparison_id=item.comparison_id,
                    comparison_item_id=item.id,
                    evidence_id=evidence.id,
                    structured_data={
                        "side": evidence.side,
                        "locator": evidence.locator,
                        "result": item.result,
                    },
                )
            )
        return result
