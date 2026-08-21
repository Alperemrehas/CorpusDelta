import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
from enum import StrEnum


class NumericKind(StrEnum):
    NUMBER = "NUMBER"
    PERCENT = "PERCENT"
    PERCENTAGE_POINT = "PERCENTAGE_POINT"


NUMERIC_PRESENTATION_POLICY_VERSION = 1
_DERIVED_PERCENTAGE_QUANTUM = Decimal("0.01")


@dataclass(frozen=True)
class NumericToken:
    raw: str
    value: Decimal
    kind: NumericKind


@dataclass(frozen=True)
class CanonicalNumericPresentation:
    value: Decimal
    display: str
    kind: NumericKind


def render_authoritative_numeric_value(
    value: str, kind: NumericKind
) -> CanonicalNumericPresentation:
    """Render a derived percentage-like value under presentation policy v1."""

    if kind not in {NumericKind.PERCENT, NumericKind.PERCENTAGE_POINT}:
        raise ValueError("Canonical presentation is limited to percentage-like values")
    try:
        exact = Decimal(value.replace(",", ""))
    except InvalidOperation as error:
        raise ValueError("Authoritative numeric value is not a valid Decimal") from error
    if not exact.is_finite():
        raise ValueError("Authoritative numeric value must be finite")
    with localcontext() as context:
        integer_digits = max(exact.adjusted() + 1, 1)
        context.prec = max(len(exact.as_tuple().digits), integer_digits + 2, 28) + 2
        canonical = exact.quantize(_DERIVED_PERCENTAGE_QUANTUM, rounding=ROUND_HALF_UP)
    suffix = "%" if kind == NumericKind.PERCENT else " percentage points"
    return CanonicalNumericPresentation(
        value=canonical,
        display=f"{canonical:.2f}{suffix}",
        kind=kind,
    )


# Avoid identifiers such as OBJ-121 while accepting signed/decimal values in prose.
_NUMBER_RE = re.compile(
    r"(?<![\w-])(?P<number>[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    r"(?P<suffix>\s*(?:%|percent|percentage\s+points?|pp))?"
    r"(?![\w-])",
    re.IGNORECASE,
)
_CALENDAR_YEAR_RE = re.compile(r"(?<!\d)(?P<year>(?:19|20)\d{2})(?!\d)")


def extract_numeric_tokens(statement: str) -> list[NumericToken]:
    """Return numeric prose tokens under the shared interpretation policy."""

    tokens: list[NumericToken] = []
    occupied_spans: list[tuple[int, int]] = []
    for match in _NUMBER_RE.finditer(statement):
        raw_number = match.group("number")
        try:
            value = Decimal(raw_number.replace(",", ""))
        except InvalidOperation:
            continue
        suffix = (match.group("suffix") or "").strip().lower()
        if suffix in {"pp", "percentage point", "percentage points"}:
            kind = NumericKind.PERCENTAGE_POINT
        elif suffix == "%" or suffix.startswith("percent"):
            kind = NumericKind.PERCENT
        else:
            kind = NumericKind.NUMBER
        tokens.append(NumericToken(raw=match.group(0).strip(), value=value, kind=kind))
        occupied_spans.append(match.span())

    # The general numeric regex intentionally excludes hyphen-adjacent identifiers such as
    # OBJ-121. Calendar-year ranges (for example, 2025-2026) are different: a fabricated
    # year in such a range must still be validated. Add four-digit calendar years that were
    # skipped only because they touch a hyphen.
    for match in _CALENDAR_YEAR_RE.finditer(statement):
        if any(start <= match.start() and match.end() <= end for start, end in occupied_spans):
            continue
        tokens.append(
            NumericToken(
                raw=match.group("year"),
                value=Decimal(match.group("year")),
                kind=NumericKind.NUMBER,
            )
        )
    return tokens


def uncited_numeric_literals(value: str) -> tuple[str, ...]:
    """Return numeric literals prohibited in uncited qualitative metadata."""

    return tuple(token.raw for token in extract_numeric_tokens(value))
