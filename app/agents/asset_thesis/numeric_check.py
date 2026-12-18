"""Percentages in generated claims must come from code or from the evidence.

A small model miscalculates ratios and borrows numbers from other periods.
Every percentage a claim states must match a code-computed figure (exactly or
rounded to a whole percent) or a percentage printed in a supplied excerpt.
Prose carries the sign in words: a computed -6.8% is written "fell 6.8%", so it
matches by magnitude, but not when the sentence says it rose.
This catches invented numbers; it cannot catch a correct number attached to
the wrong period, which evals cover.
"""

import re
from collections.abc import Iterable

_PERCENT = re.compile(r"(?<![\d.,])(\d{1,5}(?:\.\d+)?)\s?(?:%|percent\b)")
# Filing tables print a decline as "(7)%" and may split the cell: "(7 | )%".
_EXCERPT_PERCENT = re.compile(
    r"(?<![\d.,])(\d{1,5}(?:\.\d+)?)(?:[\s|)]{0,5}%|\s?percent\b)"
)
_ROSE = re.compile(
    r"\b(grew|rose|increas\w+|growth of|up|gain\w*|climb\w*|expand\w*)\b[^.;,]{0,50}$",
    re.IGNORECASE,
)
_FELL = re.compile(
    r"\b(fell|declin\w+|decreas\w+|drop\w*|down|lower|shr[ai]nk\w*|negative)\b",
    re.IGNORECASE,
)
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
        allowed.update(float(value) for value in _EXCERPT_PERCENT.findall(text))
    return allowed


def unsupported_percentages(text: str, allowed: set[float]) -> list[float]:
    """Percentages no source supports, or that turn a computed decline into a rise."""
    return [
        float(match[1])
        for match in _PERCENT.finditer(text)
        if not _supported(float(match[1]), text[: match.start()], allowed)
    ]


def _supported(value: float, before: str, allowed: set[float]) -> bool:
    if any(abs(value - known) <= _TOLERANCE for known in allowed):
        return True
    if not any(abs(value + known) <= _TOLERANCE for known in allowed):
        return False
    rose = _ROSE.search(before)
    return rose is None or _FELL.search(rose[0]) is not None
