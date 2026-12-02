"""Percentages in generated claims must come from code or from the evidence.

A small model miscalculates ratios and borrows numbers from other periods.
Every percentage a claim states must match a code-computed figure (exactly or
rounded to a whole percent) or a percentage printed in a supplied excerpt.
This catches invented numbers; it cannot catch a correct number attached to
the wrong period, which evals cover.
"""

import re
from collections.abc import Iterable

_PERCENT = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d+)?)\s?%")
_TOLERANCE = 0.051


def percentages(text: str) -> list[float]:
    return [float(value) for value in _PERCENT.findall(text)]


def allowed_percentages(
    computed: Iterable[float], excerpt_texts: Iterable[str]
) -> set[float]:
    allowed = set()
    for value in computed:
        allowed.update({round(value, 1), float(round(value))})
    for text in excerpt_texts:
        allowed.update(percentages(text))
    return allowed


def unsupported_percentages(text: str, allowed: set[float]) -> list[float]:
    return [
        value
        for value in percentages(text)
        if not any(abs(value - known) <= _TOLERANCE for known in allowed)
    ]
