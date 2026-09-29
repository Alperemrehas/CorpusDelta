"""Availability-independent temporal candidate parsing for Ask questions.

The parser detects requested temporal syntax only. It never consults persisted
editions; the planner resolves candidates against descriptor metadata afterwards.
"""

import re
from dataclasses import dataclass
from enum import StrEnum


class TemporalForm(StrEnum):
    NONE = "NONE"
    YEARS = "YEARS"
    RANGE = "RANGE"
    RELATIVE = "RELATIVE"
    MULTI = "MULTI"


class RelativeEdition(StrEnum):
    LATEST = "LATEST"
    PREVIOUS = "PREVIOUS"
    LATEST_PAIR = "LATEST_PAIR"


@dataclass(frozen=True)
class TemporalCandidates:
    years: tuple[int, ...]
    form: TemporalForm
    relative: RelativeEdition | None
    multi: bool
    conflict: bool
    conflict_detail: str | None = None

    @property
    def explicit(self) -> bool:
        return self.form in {TemporalForm.YEARS, TemporalForm.RANGE}


_YEAR_TOKEN = re.compile(r"(?<![\w.\-/$€£,])((?:19|20)\d{2})(?![\w%]|[.,]\d|-\d)")
_PREFIX_WORD = re.compile(r"([a-z]+)[\s.:#]*$", re.IGNORECASE)
_EXCLUDED_PREFIXES = {
    "page",
    "p",
    "pp",
    "section",
    "sec",
    "table",
    "figure",
    "fig",
    "item",
    "paragraph",
    "para",
    "annex",
    "chapter",
    "no",
    "number",
    "ref",
}
_YEAR = r"(?:19|20)\d{2}"
_RANGE_PATTERNS = (
    re.compile(rf"\bfrom\s+({_YEAR})\s+(?:to|through|until|till)\s+({_YEAR})\b", re.I),
    re.compile(rf"\bbetween\s+({_YEAR})\s+and\s+({_YEAR})\b", re.I),
    re.compile(rf"\b({_YEAR})\s*(?:-|–|—|to|through)\s*({_YEAR})\b", re.I),
)
_OPEN_ENDED = re.compile(rf"\b(?:since|until|till|before|after|prior to)\s+{_YEAR}\b", re.I)
_LATEST_PAIR = re.compile(
    r"\b(?:last|latest|most recent)\s+two\s+(?:editions|reports|years|versions)\b"
    r"|\b(?:latest|current|newest)\s+and\s+(?:previous|prior|preceding)\b"
    r"|\b(?:previous|prior|preceding)\s+and\s+(?:latest|current|newest)\b",
    re.I,
)
_LATEST = re.compile(
    r"\b(?:latest|most recent|current|newest)\s+(?:edition|report|year|version)\b", re.I
)
_PREVIOUS = re.compile(
    r"\b(?:previous|prior|preceding|last)\s+(?:edition|report|year|version)\b", re.I
)
_MULTI = re.compile(
    r"\bover\s+time\b"
    r"|\bacross\s+(?:all\s+|the\s+|available\s+|the\s+available\s+)?(?:editions|reports|years)\b"
    r"|\b(?:all|every)\s+(?:available\s+)?(?:editions|reports|years)\b"
    r"|\b(?:evolve|evolved|evolves|evolving|evolution|trend|trends|trended|trending|"
    r"trajectory|throughout|historically)\b",
    re.I,
)
_ALL_EDITIONS = re.compile(r"\b(?:all|every)\s+(?:available\s+)?(?:editions|reports|years)\b", re.I)


def parse_year_candidates(question: str) -> tuple[int, ...]:
    """Return four-digit years used as editions, excluding structural/numeric contexts."""

    years: set[int] = set()
    for match in _YEAR_TOKEN.finditer(question):
        prefix = _PREFIX_WORD.search(question[: match.start()])
        if prefix and prefix.group(1).casefold() in _EXCLUDED_PREFIXES:
            continue
        years.add(int(match.group(1)))
    # Bounded range syntax names both endpoints explicitly, including hyphenated spans
    # such as "2024-2026" that the year-month guard above would otherwise skip.
    for pattern in _RANGE_PATTERNS:
        for match in pattern.finditer(question):
            years.update(int(match.group(1)) for _ in (0,))
            years.add(int(match.group(2)))
    return tuple(sorted(years))


def parse_temporal_candidates(question: str) -> TemporalCandidates:
    years = parse_year_candidates(question)
    range_matched = any(pattern.search(question) for pattern in _RANGE_PATTERNS)
    latest_pair = bool(_LATEST_PAIR.search(question))
    latest = bool(_LATEST.search(question))
    previous = bool(_PREVIOUS.search(question))
    multi = bool(_MULTI.search(question))
    all_editions = bool(_ALL_EDITIONS.search(question))
    open_ended = bool(_OPEN_ENDED.search(question))

    relative: RelativeEdition | None = None
    if latest_pair or (latest and previous):
        relative = RelativeEdition.LATEST_PAIR
    elif latest:
        relative = RelativeEdition.LATEST
    elif previous:
        relative = RelativeEdition.PREVIOUS

    conflict_detail: str | None = None
    if open_ended:
        conflict_detail = "open-ended temporal range"
    elif years and all_editions:
        conflict_detail = "explicit editions combined with all editions"
    elif years and relative is not None:
        conflict_detail = "explicit editions combined with a relative edition"

    if years:
        form = TemporalForm.RANGE if range_matched else TemporalForm.YEARS
    elif relative is not None:
        form = TemporalForm.RELATIVE
    elif multi:
        form = TemporalForm.MULTI
    else:
        form = TemporalForm.NONE
    return TemporalCandidates(
        years=years,
        form=form,
        relative=relative,
        multi=multi,
        conflict=conflict_detail is not None,
        conflict_detail=conflict_detail,
    )
