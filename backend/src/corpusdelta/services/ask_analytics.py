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
    AskAnalyticalPredicate,
    AskAnalyticalPredicateGroup,
    AskAnalyticalRow,
    AskCitation,
    AskDeterministicFact,
    AskKeyChange,
    AskMetricCell,
    AskMetricCellState,
    AskNumericTableAnalysis,
    AskPredicateOperator,
    AskTableProjection,
)
from corpusdelta.services.interpretation_numeric_policy import (
    NumericKind,
    render_authoritative_numeric_value,
)
from corpusdelta.services.temporal import normalized_text, parse_numeric

_WORDS = re.compile(r"[a-z0-9]+", re.IGNORECASE)
_INCREASE_WORDS = {"increase", "increased", "higher", "more", "grew", "rose"}
_DECREASE_WORDS = {"decrease", "decreased", "fewer", "lower", "fell", "dropped"}
_DIRECTION_WORDS = _INCREASE_WORDS | _DECREASE_WORDS


@dataclass(frozen=True)
class AskAnalyticalProjectionResult:
    analysis: AskNumericTableAnalysis
    citations: list[AskCitation]
    facts: list[AskDeterministicFact]


@dataclass(frozen=True)
class ParsedPredicates:
    intent: bool
    supported: bool
    groups: list[AskAnalyticalPredicateGroup]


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


def _predicate_operator(tokens: list[str]) -> AskPredicateOperator | None:
    directions = [token for token in tokens if token in _DIRECTION_WORDS]
    if len(set(directions) & _INCREASE_WORDS) and len(set(directions) & _DECREASE_WORDS):
        return None
    if any(token in _INCREASE_WORDS for token in directions):
        return AskPredicateOperator.INCREASED
    if any(token in _DECREASE_WORDS for token in directions):
        return AskPredicateOperator.DECREASED
    return None


def _leading_operator(tokens: list[str]) -> AskPredicateOperator | None:
    connectors = {"and", "while", "but", "also", "either", "or"}
    start = max(
        (index + 1 for index, token in enumerate(tokens) if token in connectors),
        default=0,
    )
    return _predicate_operator(tokens[start:])


def _trailing_operator(tokens: list[str]) -> AskPredicateOperator | None:
    connectors = {"and", "while", "but", "either", "or"}
    end = next((index for index, token in enumerate(tokens) if token in connectors), len(tokens))
    return _predicate_operator(tokens[:end])


def _parse_predicate_groups(question: str, metrics: list[str]) -> ParsedPredicates:
    question_tokens = _tokens(question)
    intent = bool(set(question_tokens) & _DIRECTION_WORDS)
    if not intent:
        return ParsedPredicates(intent=False, supported=True, groups=[])
    occurrences: list[tuple[int, int, str]] = []
    for metric in metrics:
        metric_tokens = _tokens(metric)
        position = _phrase_position(question_tokens, metric)
        if position is not None:
            occurrences.append((position, position + len(metric_tokens), metric))
    occurrences.sort(key=lambda value: (value[0], value[2]))
    if not occurrences:
        return ParsedPredicates(intent=True, supported=False, groups=[])
    if any(
        question_tokens[index] == "not"
        and any(token in _DIRECTION_WORDS for token in question_tokens[index + 1 : index + 3])
        for index in range(len(question_tokens))
    ):
        return ParsedPredicates(intent=True, supported=False, groups=[])

    group_indexes: list[list[int]] = [[0]]
    for index in range(1, len(occurrences)):
        previous_end = occurrences[index - 1][1]
        position = occurrences[index][0]
        connector = set(question_tokens[previous_end:position])
        if "or" in connector and not ({"and", "while", "but"} & connector):
            group_indexes[-1].append(index)
        elif {"and", "while", "but"} & connector:
            group_indexes.append([index])
        else:
            return ParsedPredicates(intent=True, supported=False, groups=[])

    operators: list[AskPredicateOperator | None] = []
    for index, (position, end, _metric) in enumerate(occurrences):
        previous_end = occurrences[index - 1][1] if index else 0
        next_position = (
            occurrences[index + 1][0] if index + 1 < len(occurrences) else len(question_tokens)
        )
        leading = _leading_operator(question_tokens[previous_end:position])
        trailing = _trailing_operator(question_tokens[end:next_position])
        if leading is not None and trailing is not None and leading != trailing:
            return ParsedPredicates(intent=True, supported=False, groups=[])
        operators.append(leading or trailing)

    groups: list[AskAnalyticalPredicateGroup] = []
    for indexes in group_indexes:
        group_operators = {operators[index] for index in indexes if operators[index] is not None}
        if len(group_operators) != 1:
            return ParsedPredicates(intent=True, supported=False, groups=[])
        shared_operator = group_operators.pop()
        assert shared_operator is not None
        groups.append(
            AskAnalyticalPredicateGroup(
                alternatives=[
                    AskAnalyticalPredicate(metric=occurrences[index][2], operator=shared_operator)
                    for index in indexes
                ]
            )
        )
    return ParsedPredicates(
        intent=True,
        supported=True,
        groups=groups,
    )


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
        all_headers: list[str] = []
        for item in table_items:
            metric_row_indexes = {int(value) for value in item.result.get("row_key_columns", [])}
            for headers in (
                item.result.get("source_headers", []),
                item.result.get("target_headers", []),
            ):
                for index, header in enumerate(headers):
                    if index not in metric_row_indexes and str(header) not in all_headers:
                        all_headers.append(str(header))
        requested = _requested_metrics(question, all_headers)
        if not requested:
            return None

        numeric_by_parent: dict[uuid.UUID, list[ComparisonItem]] = defaultdict(list)
        for item in items:
            if item.item_type == "NUMERIC" and item.parent_item_id:
                numeric_by_parent[item.parent_item_id].append(item)
        scored: list[tuple[int, int, ComparisonItem, list[str]]] = []
        question_tokens = _tokens(question)
        normalized_question = normalized_text(question)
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
            row_keys = {
                normalized_text(str(numeric.result.get("row_key", "")))
                for numeric in numeric_by_parent.get(item.id, [])
            }
            if any(
                key and re.search(rf"(?<!\w){re.escape(key)}(?!\w)", normalized_question)
                for key in row_keys
            ):
                dimension_score += 2
            scored.append((len(matched), dimension_score, item, matched))
        candidates = [value for value in scored if value[0] > 0]
        if not candidates:
            return None

        projected: list[
            tuple[
                int,
                int,
                ComparisonItem,
                AskTableProjection,
                list[tuple[int, AskCitation]],
                list[AskDeterministicFact],
            ]
        ] = []
        citations: dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID], tuple[int, AskCitation]] = {}
        facts: list[AskDeterministicFact] = []
        for metric_score, dimension_score, table_item, _matched in candidates:
            projection, table_citations, table_facts = self._project_table(
                session,
                question=question,
                comparison=comparison,
                table_item=table_item,
                numeric_items=numeric_by_parent.get(table_item.id, []),
                requested_metrics=requested,
                documents=documents,
                row_limit=self.settings.ask_max_analysis_rows,
                source_year=source_year,
                target_year=target_year,
            )
            projected.append(
                (
                    metric_score,
                    dimension_score,
                    table_item,
                    projection,
                    table_citations,
                    table_facts,
                )
            )
        projected.sort(
            key=lambda value: (
                -value[0],
                -value[1],
                -value[3].coverage.authoritative_cells,
                value[2].ordinal,
                str(value[2].id),
            )
        )
        projections = [value[3] for value in projected]
        for _metric, _dimension, _item, _projection, table_citations, table_facts in projected:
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
                selected_table_item_id=projections[0].table_item_id,
                deterministic_summary=projections[0].deterministic_summary,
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

        predicates = _parse_predicate_groups(question, requested_metrics)
        predicate_groups = predicates.groups
        filtered_rows = (
            []
            if predicates.intent and not predicates.supported
            else [
                row
                for row in all_rows
                if not predicate_groups or self._matches_predicates(row, predicate_groups)
            ]
        )
        authoritative = 0
        unavailable_count = 0
        changes_by_metric: dict[str, list[tuple[Decimal, str, AskMetricCell]]] = defaultdict(list)
        increases: dict[str, int] = defaultdict(int)
        decreases: dict[str, int] = defaultdict(int)
        for row in filtered_rows:
            for cell in row.metrics:
                if cell.state != AskMetricCellState.AUTHORITATIVE_CHANGE:
                    unavailable_count += 1
                    continue
                authoritative += 1
                assert cell.absolute_delta is not None
                delta = Decimal(cell.absolute_delta)
                if delta > 0:
                    increases[cell.metric] += 1
                elif delta < 0:
                    decreases[cell.metric] += 1
                changes_by_metric[cell.metric].append((abs(delta), row.normalized_key, cell))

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
                row = next(value for value in filtered_rows if value.normalized_key == key)
                assert cell.source_value is not None and cell.target_value is not None
                direction = (
                    AskPredicateOperator.INCREASED
                    if Decimal(cell.absolute_delta) > 0
                    else AskPredicateOperator.DECREASED
                )
                key_changes.append(
                    AskKeyChange(
                        fact_id=cell.fact_id,
                        metric=metric,
                        normalized_row_key=key,
                        display_label=row.display_label,
                        source_value=cell.source_value,
                        target_value=cell.target_value,
                        absolute_delta=cell.absolute_delta,
                        absolute_delta_display=cell.absolute_delta_display,
                        relative_percentage_change_display=(
                            cell.relative_percentage_change_display
                        ),
                        percentage_point_delta_display=cell.percentage_point_delta_display,
                        direction=direction,
                        comparison_item_id=cell.comparison_item_id,
                    )
                )
        total_rows = len(population)
        matched_rows = len(filtered_rows)
        rows = filtered_rows[:row_limit]
        returned_rows = len(rows)
        summary = self._deterministic_summary(
            filtered_rows,
            key_changes,
            predicate_groups=predicate_groups,
            predicate_incomplete=predicates.intent and not predicates.supported,
            row_scoped=bool(scoped),
            total_rows=total_rows,
        )
        projection = AskTableProjection(
            table_item_id=table_item.id,
            source_table_id=source_table.id,
            target_table_id=target_table.id,
            dimension_labels=[source_headers[source_key_index]],
            requested_metrics=requested_metrics,
            available_metrics=available,
            unavailable_metrics=unavailable,
            predicate_groups=predicate_groups,
            citation_ids=[],
            deterministic_summary=summary,
            coverage=AskAnalysisCoverage(
                total_rows=total_rows,
                matched_rows=matched_rows,
                returned_rows=returned_rows,
                omitted_rows=matched_rows - returned_rows,
                truncated=returned_rows < matched_rows,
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
        visible_citations = [
            (ordinal, citation)
            for ordinal, citation in citations
            if citation.comparison_item_id in visible_item_ids
        ]
        projection.citation_ids = list(
            dict.fromkeys(citation.citation_id for _ordinal, citation in visible_citations)
        )
        return (
            projection,
            visible_citations,
            [fact for fact in facts if fact.fact_id in visible_fact_ids],
        )

    @staticmethod
    def _matches_predicates(
        row: AskAnalyticalRow, groups: list[AskAnalyticalPredicateGroup]
    ) -> bool:
        cells = {normalized_text(cell.metric): cell for cell in row.metrics}
        for group in groups:
            matched = False
            for predicate in group.alternatives:
                cell = cells.get(normalized_text(predicate.metric))
                if (
                    cell is None
                    or cell.state != AskMetricCellState.AUTHORITATIVE_CHANGE
                    or cell.absolute_delta is None
                ):
                    continue
                delta = Decimal(cell.absolute_delta)
                matched = (predicate.operator == AskPredicateOperator.INCREASED and delta > 0) or (
                    predicate.operator == AskPredicateOperator.DECREASED and delta < 0
                )
                if matched:
                    break
            if not matched:
                return False
        return True

    @staticmethod
    def _deterministic_summary(
        rows: list[AskAnalyticalRow],
        key_changes: list[AskKeyChange],
        *,
        predicate_groups: list[AskAnalyticalPredicateGroup],
        predicate_incomplete: bool,
        row_scoped: bool,
        total_rows: int,
    ) -> str:
        if predicate_incomplete:
            return (
                "The requested predicate could not be evaluated using the supported "
                "deterministic comparison grammar; no rows were matched."
            )
        if predicate_groups:
            return (
                f"{len(rows)} rows satisfied the authoritative comparison conditions. "
                "Representative matches are shown below; unavailable comparisons remain "
                "explicit."
            )
        if row_scoped:
            statements: list[str] = []
            for row in rows:
                for cell in row.metrics:
                    if cell.state != AskMetricCellState.AUTHORITATIVE_CHANGE:
                        continue
                    statements.append(
                        f"{row.display_label} · {cell.metric} changed from "
                        f"{cell.source_value} to {cell.target_value} "
                        f"({cell.absolute_delta_display})."
                    )
                    if len(statements) == 3:
                        return " ".join(statements)
            return " ".join(statements) or (
                "The selected row has no authoritative numeric-change items for the "
                "requested metrics; unavailable comparisons remain explicit."
            )
        base = (
            f"{total_rows} rows are in scope. Authoritative comparisons are shown where "
            "available; missing authority remains explicit."
        )
        if not key_changes:
            return base
        examples = "; ".join(
            f"{change.display_label} · {change.metric}: {change.source_value} to "
            f"{change.target_value} ({change.absolute_delta_display})"
            for change in key_changes[:3]
        )
        return f"{base} Largest authoritative changes include {examples}."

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
