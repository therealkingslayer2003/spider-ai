"""Valuation label in code: the price against the model range."""

from typing import Literal

ValuationLabel = Literal[
    "undervalued", "fairly_valued", "overvalued", "uncertain", "not_applicable"
]


def model_range(values: list[float | None]) -> tuple[float, float] | None:
    valid = [value for value in values if value is not None and value > 0]
    return (min(valid), max(valid)) if valid else None


def valuation_label(
    price: float | None, value_range: tuple[float, float] | None
) -> ValuationLabel:
    """Below the range: undervalued; within: fairly_valued; above: overvalued."""
    if price is None or value_range is None:
        return "uncertain"
    low, high = value_range
    if price < low:
        return "undervalued"
    if price > high:
        return "overvalued"
    return "fairly_valued"
