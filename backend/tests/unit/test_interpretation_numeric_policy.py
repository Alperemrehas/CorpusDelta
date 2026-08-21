from decimal import Decimal

import pytest

from corpusdelta.services.interpretation_numeric_policy import (
    NUMERIC_PRESENTATION_POLICY_VERSION,
    NumericKind,
    render_authoritative_numeric_value,
)


@pytest.mark.parametrize(
    ("exact", "display"),
    [
        ("28.75472501730288026406857265", "28.75%"),
        ("75.10170870626525630593978845", "75.10%"),
        ("4.761904761904761904761904762", "4.76%"),
        ("105.8823529411764705882352941", "105.88%"),
        ("0", "0.00%"),
        ("2.345", "2.35%"),
        ("-2.345", "-2.35%"),
    ],
)
def test_percent_policy_v1_uses_half_up_two_decimal_display(exact: str, display: str) -> None:
    rendered = render_authoritative_numeric_value(exact, NumericKind.PERCENT)

    assert NUMERIC_PRESENTATION_POLICY_VERSION == 1
    assert rendered.display == display
    assert rendered.value == Decimal(display.removesuffix("%"))
    assert rendered.kind == NumericKind.PERCENT


def test_percentage_point_policy_preserves_its_distinct_unit() -> None:
    positive = render_authoritative_numeric_value("8", NumericKind.PERCENTAGE_POINT)
    negative = render_authoritative_numeric_value("-2.345", NumericKind.PERCENTAGE_POINT)

    assert positive.display == "8.00 percentage points"
    assert negative.display == "-2.35 percentage points"
    assert positive.kind == NumericKind.PERCENTAGE_POINT


def test_ordinary_numbers_have_no_canonical_rounded_presentation() -> None:
    with pytest.raises(ValueError, match="percentage-like"):
        render_authoritative_numeric_value("1.234", NumericKind.NUMBER)
