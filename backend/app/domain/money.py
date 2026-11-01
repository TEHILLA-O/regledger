"""Currency-aware decimal arithmetic.

Binary floating point is never used for amounts. Values that arrive as floats
are rejected rather than quietly coerced, because a float has already lost
information.
"""

from decimal import Decimal, ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP
from typing import Iterable

CURRENCY_SCALE: dict[str, Decimal] = {
    "GBP": Decimal("0.01"),
    "EUR": Decimal("0.01"),
    "USD": Decimal("0.01"),
    "JPY": Decimal("1"),
    "BHD": Decimal("0.001"),
}

ROUNDING = {
    "HALF_EVEN": ROUND_HALF_EVEN,
    "HALF_UP": ROUND_HALF_UP,
    "DOWN": ROUND_DOWN,
}

ZERO = Decimal("0")


def to_decimal(value: Decimal | str | int) -> Decimal:
    if isinstance(value, float):
        raise TypeError("Money values must not be created from binary floats")
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def scale_for(currency: str) -> Decimal:
    code = currency.upper()
    if code not in CURRENCY_SCALE:
        raise ValueError(f"Unsupported ISO currency code: {currency}")
    return CURRENCY_SCALE[code]


def money(value: Decimal | str | int, currency: str, rounding: str = "HALF_EVEN") -> Decimal:
    """Round an amount to the currency's minor unit."""
    if rounding not in ROUNDING:
        raise ValueError(f"Unsupported rounding rule: {rounding}")
    return to_decimal(value).quantize(scale_for(currency), rounding=ROUNDING[rounding])


def percent_fee(amount: Decimal, rate: Decimal, currency: str, rounding: str = "HALF_EVEN") -> Decimal:
    """Contractual fee. Rate is a decimal fraction: 0.02 means 2 percent."""
    return money(to_decimal(amount) * to_decimal(rate), currency, rounding)


def within_tolerance(left: Decimal, right: Decimal, tolerance: Decimal) -> bool:
    if tolerance < ZERO:
        raise ValueError("Tolerance cannot be negative")
    return abs(to_decimal(left) - to_decimal(right)) <= tolerance


def signed_difference(expected: Decimal, actual: Decimal, currency: str, rounding: str = "HALF_EVEN") -> Decimal:
    """Positive when less money arrived than expected."""
    return money(to_decimal(expected) - to_decimal(actual), currency, rounding)


def sum_money(values: Iterable[Decimal], currency: str, rounding: str = "HALF_EVEN") -> Decimal:
    total = ZERO
    for value in values:
        total += to_decimal(value)
    return money(total, currency, rounding)


def allocate_without_overflow(requested: Decimal, *caps: Decimal) -> Decimal:
    """Largest amount that can be taken without passing any cap."""
    amount = to_decimal(requested)
    for cap in caps:
        amount = min(amount, to_decimal(cap))
    if amount < ZERO:
        return ZERO
    return amount
