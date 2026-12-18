"""Percentages in generated claims must come from code or from the evidence.

A small model miscalculates ratios and borrows numbers from other periods.
Every percentage a claim states must match a code-computed figure (exactly or
rounded to a whole percent) or a percentage printed in a supplied excerpt.
Prose carries the sign in words: a computed -6.8% is written "fell 6.8%", so it
matches by magnitude, but not when the sentence says it rose.
A quarter's amount called a fiscal year's is caught too, because code knows which
amounts are quarterly, and so is "increased to 60% from 62%". Other period
mix-ups are left to the evals.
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


_AMOUNT = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s?(billion|million|[BM])\b")
_SCALE = {"billion": 1e9, "B": 1e9, "million": 1e6, "M": 1e6}
_YEAR = re.compile(
    r"\b(?:FY\s?\d{2,4}|fiscal (?:year )?\d{4}|full[- ]year|annual)\b", re.IGNORECASE
)
_QUARTER = re.compile(
    r"\b(?:Q[1-4]|quarter\w*|three[- ]months?|three-month)\b", re.IGNORECASE
)
_SENTENCE = re.compile(r"(?<=[.;!?])\s+")


_DOLLARS = re.compile(
    r"\$\s?(\d[\d,]*(?:\.\d+)?)(?:\s?(trillion|billion|million|[TBM])\b)?"
)
_DOLLAR_SCALE = {"trillion": 1e12, "T": 1e12, **_SCALE}


def unsupported_dollars(text: str, inputs: str) -> list[str]:
    """Dollar figures the inputs do not print, allowing for rounding and units.

    "$2.0-$3.0 billion" leaves its first number without a unit, so a number
    without one is compared as printed.
    """
    known = _DOLLARS.findall(inputs)
    printed = [float(number.replace(",", "")) for number, _ in known]
    scaled = [
        value * _DOLLAR_SCALE.get(unit, 1)
        for value, (_, unit) in zip(printed, known, strict=True)
    ]
    found = []
    for match in _DOLLARS.finditer(text):
        number, unit = match.groups()
        value = float(number.replace(",", ""))
        scale = _DOLLAR_SCALE.get(unit, 1)
        rounding = 0.501 * 10 ** -len(number.partition(".")[2]) * scale
        candidates = scaled if unit else [*scaled, *printed]
        if not any(abs(value * scale - known) <= rounding for known in candidates):
            found.append(match[0])
    return found


def quarters_called_years(text: str, quarter_amounts: Iterable[float]) -> list[str]:
    """Amounts of one quarter in a sentence that speaks only of a fiscal year."""
    known = [abs(amount) for amount in quarter_amounts if amount]
    found = []
    for sentence in _SENTENCE.split(text):
        if not _YEAR.search(sentence) or _QUARTER.search(sentence):
            continue
        for match in _AMOUNT.finditer(sentence):
            value = float(match[1].replace(",", "")) * _SCALE[match[2]]
            if any(abs(value / amount - 1) < 0.002 for amount in known):
                found.append(match[0])
    return found


_MOVE = re.compile(
    r"\b(?P<up>increased|rose|grew|expanded|improved|climbed)\b|"
    r"\b(?P<down>decreased|fell|declined|dropped|contracted|narrowed)\b",
    re.IGNORECASE,
)
_TO_FROM = re.compile(
    r"^[^.;%$]{0,30}\bto (?P<new>\d+(?:\.\d+)?)%[^.;%$]{0,40}\bfrom "
    r"(?P<old>\d+(?:\.\d+)?)%"
)


def reversed_moves(text: str) -> list[str]:
    """Two true percentages joined by a verb that says the opposite."""
    found = []
    for move in _MOVE.finditer(text):
        pair = _TO_FROM.match(text[move.end() :])
        if pair is None:
            continue
        rise = float(pair["new"]) - float(pair["old"])
        if (move["up"] and rise < 0) or (move["down"] and rise > 0):
            found.append(f"{move[0]}{pair[0]}")
    return found
