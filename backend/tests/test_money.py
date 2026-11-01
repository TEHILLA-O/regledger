"""Unit tests for exact money handling."""

from decimal import Decimal

import pytest

from app.domain.money import money, percent_fee, sum_money, to_decimal, within_tolerance


def test_rejects_binary_float():
    with pytest.raises(TypeError):
        to_decimal(0.1)  # type: ignore[arg-type]


def test_point_one_plus_point_two():
    assert money("0.10", "GBP") + money("0.20", "GBP") == Decimal("0.30")


def test_bankers_rounding_for_fees():
    # 10.25 * 2% = 0.205, half-even rounds the trailing 5 to an even 0.
    assert percent_fee(Decimal("10.25"), Decimal("0.02"), "GBP") == Decimal("0.20")
    assert percent_fee(Decimal("10000"), Decimal("0.02"), "GBP") == Decimal("200.00")
    assert percent_fee(Decimal("10.01"), Decimal("0.02"), "GBP") == Decimal("0.20")


def test_tolerance_boundary():
    assert within_tolerance(Decimal("10.00"), Decimal("10.01"), Decimal("0.01"))
    assert not within_tolerance(Decimal("10.00"), Decimal("10.02"), Decimal("0.01"))


def test_currency_scale_and_sum():
    assert money("10.239", "JPY") == Decimal("10")
    assert sum_money([Decimal("0.10"), Decimal("0.20"), Decimal("0.30")], "GBP") == Decimal("0.60")


def test_unknown_currency():
    with pytest.raises(ValueError):
        money("1.00", "XYZ")
