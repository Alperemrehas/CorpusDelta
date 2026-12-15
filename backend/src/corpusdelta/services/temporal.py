import math
import re
import unicodedata
import uuid
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from typing import Any

from corpusdelta.models.document import DocumentSection, DocumentTable

SPACE_RE = re.compile(r"\s+")
LEADING_SECTION_RE = re.compile(
    r"^(?:(?:section|chapter|appendix)\s+)?(?:[a-z]|\d+(?:\.\d+)*)[\s.:)\-]+",
    re.IGNORECASE,
)
YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
PERIOD_YEAR_RE = re.compile(r"(?<!\w)(?:fy\s*)?([0-9]{4})(?!\w)")
NUMBER_RE = re.compile(r"^\s*([€£$])?\s*(\()?([+-]?[\d,]+(?:\.\d+)?)\)?\s*(%)?\s*$")


def structural_heading(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    normalized = normalized.replace("–", "-").replace("—", "-")
    return SPACE_RE.sub(" ", normalized).strip(" .:;-\t\n")


def semantic_heading(value: str) -> str:
    normalized = LEADING_SECTION_RE.sub("", structural_heading(value))
    return YEAR_RE.sub("<year>", normalized).strip(" .:;-")


@dataclass(frozen=True)
class SectionNode:
    section: DocumentSection
    path: tuple[str, ...]
    semantic_path: tuple[str, ...]
    occurrence: int
    position: float
    parent_id: uuid.UUID | None


@dataclass(frozen=True)
class SectionMatch:
    source: SectionNode | None
    target: SectionNode | None
    method: str
    score: float | None
    change_type: str
    candidates: tuple[tuple[uuid.UUID, float], ...] = ()


def section_nodes(sections: list[DocumentSection]) -> list[SectionNode]:
    ordered = sorted(sections, key=lambda item: item.ordinal)
    by_id = {item.id: item for item in ordered}
    sibling_counts: Counter[tuple[uuid.UUID | None, str]] = Counter()
    nodes: list[SectionNode] = []
    for section in ordered:
        if section.parent_section_id is None and section.level == 0:
            nodes.append(SectionNode(section, (), (), 0, 0.0, None))
            continue
        chain: list[DocumentSection] = []
        current: DocumentSection | None = section
        visited: set[uuid.UUID] = set()
        while current is not None and current.id not in visited:
            visited.add(current.id)
            if not (current.parent_section_id is None and current.level == 0):
                chain.append(current)
            current = by_id.get(current.parent_section_id) if current.parent_section_id else None
        chain.reverse()
        key = (section.parent_section_id, semantic_heading(section.title))
        occurrence = sibling_counts[key]
        sibling_counts[key] += 1
        nodes.append(
            SectionNode(
                section=section,
                path=tuple(structural_heading(item.title) for item in chain),
                semantic_path=tuple(semantic_heading(item.title) for item in chain),
                occurrence=occurrence,
                position=section.ordinal / max(1, len(ordered) - 1),
                parent_id=section.parent_section_id,
            )
        )
    return nodes


def _similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, left, right).ratio()


def _mutual_matches(
    sources: list[SectionNode],
    targets: list[SectionNode],
    scores: dict[tuple[uuid.UUID, uuid.UUID], float],
    *,
    threshold: float,
    margin: float,
    method: str,
) -> list[SectionMatch]:
    result: list[SectionMatch] = []
    for source in sources:
        ranked = sorted(
            (
                (target, scores.get((source.section.id, target.section.id), -1.0))
                for target in targets
            ),
            key=lambda item: (-item[1], str(item[0].section.id)),
        )
        if not ranked or ranked[0][1] < threshold:
            continue
        target, score = ranked[0]
        if len(ranked) > 1 and score - ranked[1][1] < margin:
            continue
        reverse = sorted(
            (
                (candidate, scores.get((candidate.section.id, target.section.id), -1.0))
                for candidate in sources
            ),
            key=lambda item: (-item[1], str(item[0].section.id)),
        )
        if reverse[0][0].section.id != source.section.id:
            continue
        if len(reverse) > 1 and score - reverse[1][1] < margin:
            continue
        result.append(SectionMatch(source, target, method, score, "MODIFIED"))
    return result


def align_sections(
    source_sections: list[DocumentSection],
    target_sections: list[DocumentSection],
    *,
    fuzzy_threshold: float,
    ambiguity_margin: float,
    semantic_scores: dict[tuple[uuid.UUID, uuid.UUID], float] | None = None,
    semantic_threshold: float = 1.0,
) -> list[SectionMatch]:
    source_nodes = section_nodes(source_sections)
    target_nodes = section_nodes(target_sections)
    matches: list[SectionMatch] = []
    used_source: set[uuid.UUID] = set()
    used_target: set[uuid.UUID] = set()

    source_roots = [node for node in source_nodes if not node.path]
    target_roots = [node for node in target_nodes if not node.path]
    if source_roots and target_roots:
        matches.append(
            SectionMatch(source_roots[0], target_roots[0], "SYNTHETIC_ROOT", 1.0, "MODIFIED")
        )
        used_source.add(source_roots[0].section.id)
        used_target.add(target_roots[0].section.id)

    for source in source_nodes:
        if source.section.id in used_source:
            continue
        candidates = [
            target
            for target in target_nodes
            if target.section.id not in used_target
            and target.path == source.path
            and target.occurrence == source.occurrence
        ]
        if len(candidates) == 1:
            target = candidates[0]
            matches.append(SectionMatch(source, target, "EXACT_PATH", 1.0, "MODIFIED"))
            used_source.add(source.section.id)
            used_target.add(target.section.id)

    for source in source_nodes:
        if source.section.id in used_source:
            continue
        candidates = [
            target
            for target in target_nodes
            if target.section.id not in used_target
            and semantic_heading(target.section.title) == semantic_heading(source.section.title)
            and abs(len(target.path) - len(source.path)) <= 1
        ]
        if len(candidates) == 1:
            target = candidates[0]
            matches.append(SectionMatch(source, target, "NORMALIZED_HEADING", 0.95, "MODIFIED"))
            used_source.add(source.section.id)
            used_target.add(target.section.id)

    remaining_source = [node for node in source_nodes if node.section.id not in used_source]
    remaining_target = [node for node in target_nodes if node.section.id not in used_target]
    fuzzy_scores: dict[tuple[uuid.UUID, uuid.UUID], float] = {}
    for source in remaining_source:
        for target in remaining_target:
            heading = _similarity(
                semantic_heading(source.section.title), semantic_heading(target.section.title)
            )
            position = 1.0 - min(1.0, abs(source.position - target.position))
            depth = 1.0 if abs(len(source.path) - len(target.path)) <= 1 else 0.0
            fuzzy_scores[(source.section.id, target.section.id)] = (
                0.70 * heading + 0.20 * position + 0.10 * depth
            )
    fuzzy = _mutual_matches(
        remaining_source,
        remaining_target,
        fuzzy_scores,
        threshold=fuzzy_threshold,
        margin=ambiguity_margin,
        method="STRUCTURAL_FUZZY",
    )
    for match in fuzzy:
        matches.append(match)
        used_source.add(match.source.section.id)  # type: ignore[union-attr]
        used_target.add(match.target.section.id)  # type: ignore[union-attr]

    if semantic_scores:
        remaining_source = [node for node in source_nodes if node.section.id not in used_source]
        remaining_target = [node for node in target_nodes if node.section.id not in used_target]
        semantic = _mutual_matches(
            remaining_source,
            remaining_target,
            semantic_scores,
            threshold=semantic_threshold,
            margin=ambiguity_margin,
            method="SEMANTIC",
        )
        for match in semantic:
            matches.append(match)
            used_source.add(match.source.section.id)  # type: ignore[union-attr]
            used_target.add(match.target.section.id)  # type: ignore[union-attr]

    for source in source_nodes:
        if source.section.id not in used_source:
            possible_candidates = sorted(
                (
                    (
                        target.section.id,
                        fuzzy_scores.get((source.section.id, target.section.id), 0.0),
                    )
                    for target in target_nodes
                    if target.section.id not in used_target
                ),
                key=lambda item: (-item[1], str(item[0])),
            )[:3]
            ambiguous = bool(
                possible_candidates
                and possible_candidates[0][1] >= fuzzy_threshold - ambiguity_margin
            )
            matches.append(
                SectionMatch(
                    source,
                    None,
                    "AMBIGUOUS" if ambiguous else "UNMATCHED",
                    possible_candidates[0][1] if ambiguous else None,
                    "UNRESOLVED" if ambiguous else "REMOVED",
                    tuple(possible_candidates) if ambiguous else (),
                )
            )
    for target in target_nodes:
        if target.section.id not in used_target:
            matches.append(SectionMatch(None, target, "UNMATCHED", None, "ADDED"))
    return sorted(
        matches,
        key=lambda item: (
            item.source.section.ordinal if item.source else 10**9,
            item.target.section.ordinal if item.target else 10**9,
        ),
    )


def normalized_text(value: str) -> str:
    return SPACE_RE.sub(" ", unicodedata.normalize("NFKC", value).casefold()).strip()


@dataclass(frozen=True)
class NumericValue:
    raw: Any
    value: Decimal | None
    is_percentage: bool
    comparable: bool


def parse_numeric(raw: Any) -> NumericValue:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return NumericValue(raw, None, False, False)
    if isinstance(raw, bool):
        return NumericValue(raw, None, False, False)
    if isinstance(raw, (int, float, Decimal)):
        try:
            return NumericValue(raw, Decimal(str(raw)), False, True)
        except InvalidOperation:
            return NumericValue(raw, None, False, False)
    match = NUMBER_RE.match(str(raw))
    if not match:
        return NumericValue(raw, None, False, False)
    negative = bool(match.group(2))
    try:
        value = Decimal(match.group(3).replace(",", ""))
    except InvalidOperation:
        return NumericValue(raw, None, False, False)
    if negative:
        value = -value
    return NumericValue(raw, value, bool(match.group(4)), True)


def numeric_delta(source: Any, target: Any) -> dict[str, Any]:
    old = parse_numeric(source)
    new = parse_numeric(target)
    result: dict[str, Any] = {
        "source_raw": source,
        "target_raw": target,
        "comparable": old.comparable and new.comparable,
    }
    if not result["comparable"]:
        result["reason"] = "MISSING_OR_NON_NUMERIC"
        return result
    assert old.value is not None and new.value is not None
    delta = new.value - old.value
    result.update(
        source_value=str(old.value), target_value=str(new.value), absolute_delta=str(delta)
    )
    if old.value == 0:
        result["relative_percentage_change"] = None
        result["reason"] = "BASELINE_ZERO"
    else:
        result["relative_percentage_change"] = str((delta / abs(old.value)) * Decimal(100))
    if old.is_percentage and new.is_percentage:
        result["percentage_point_delta"] = str(delta)
    else:
        result["percentage_point_delta"] = None
    return result


def canonical_headers(table: DocumentTable) -> list[str]:
    return [
        semantic_heading(str(value)) or f"column_{index}"
        for index, value in enumerate(table.headers)
    ]


def numeric_headers(table: DocumentTable) -> list[str]:
    headers = []
    for index, value in enumerate(table.headers):
        label = structural_heading(str(value)) if value is not None else ""
        year = PERIOD_YEAR_RE.fullmatch(label)
        if year:
            label = year[1]
        elif not PERIOD_YEAR_RE.search(label):
            label = semantic_heading(label)
        headers.append(label or f"column_{index}")
    return headers


def table_similarity(source: DocumentTable, target: DocumentTable) -> tuple[float, str]:
    left_caption = semantic_heading(source.caption or "")
    right_caption = semantic_heading(target.caption or "")
    if left_caption and left_caption == right_caption:
        return 1.0, "EXACT_CAPTION"
    left_headers = canonical_headers(source)
    right_headers = canonical_headers(target)
    if Counter(left_headers) == Counter(right_headers):
        return 0.95, "EXACT_HEADERS"
    header_score = _similarity("|".join(sorted(left_headers)), "|".join(sorted(right_headers)))
    caption_score = (
        _similarity(left_caption, right_caption) if left_caption or right_caption else 0.0
    )
    return 0.75 * header_score + 0.25 * caption_score, "STRUCTURAL_HEADERS"


def discover_row_key(
    source_rows: list[list[Any]], target_rows: list[list[Any]], column_pairs: list[tuple[int, int]]
) -> tuple[int, int] | None:
    candidates: list[tuple[float, int, int]] = []
    for source_index, target_index in column_pairs:
        source_values = [
            numeric_row_label(row[source_index]) for row in source_rows if source_index < len(row)
        ]
        target_values = [
            numeric_row_label(row[target_index]) for row in target_rows if target_index < len(row)
        ]
        if not source_values or not target_values:
            continue
        source_nonblank = [value for value in source_values if value]
        target_nonblank = [value for value in target_values if value]
        if not source_nonblank or not target_nonblank:
            continue
        uniqueness = min(
            len(set(source_nonblank)) / len(source_nonblank),
            len(set(target_nonblank)) / len(target_nonblank),
        )
        completeness = min(
            len(source_nonblank) / len(source_values), len(target_nonblank) / len(target_values)
        )
        overlap = len(set(source_nonblank) & set(target_nonblank)) / max(
            1, len(set(source_nonblank) | set(target_nonblank))
        )
        score = 0.5 * uniqueness + 0.2 * completeness + 0.3 * overlap
        if uniqueness == 1.0:
            candidates.append((score, source_index, target_index))
    candidates.sort(reverse=True)
    if not candidates or candidates[0][0] < 0.65:
        return None
    if len(candidates) > 1 and candidates[0][0] - candidates[1][0] < 0.03:
        return None
    return candidates[0][1], candidates[0][2]


def numeric_row_label(value: Any) -> str:
    return "" if value is None else normalized_text(str(value))


def cosine(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    return numerator / (left_norm * right_norm) if left_norm and right_norm else 0.0
