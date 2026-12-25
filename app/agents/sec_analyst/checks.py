"""Every figure in an answer must be printed in the passages it cites.

Percentages are compared with percentages. Other numbers match a printed one after
rounding, and a table cell may stand for thousands, millions or billions, because its
unit sits in a header. A year must be named too, so a guessed due date is caught. Plain
numbers up to 31 (days, months, "FY 26") are left alone.
"""

import re
from collections.abc import Sequence

from app.agents.asset_thesis.numeric_check import (
    allowed_percentages,
    percentages,
    reversed_moves,
    unsupported_percentages,
)
from app.agents.sec_analyst.units import stated_units

_UNITS = {
    "thousand": 1e3,
    "million": 1e6,
    "billion": 1e9,
    "trillion": 1e12,
    "K": 1e3,
    "M": 1e6,
    "B": 1e9,
    "T": 1e12,
}
_NUMBER = re.compile(
    r"(?<![\w.,])(\d[\d,]*(?:\.\d+)?)"
    r"(?:[\s-]?(thousand|million|billion|trillion)\b|([KMBT])\b)?"
    r"(?!\s?(?:%|percent\b))"
)
_ADVICE = re.compile(
    r"\b(?:undervalued|overvalued|fair value of the (?:stock|shares)|price target|"
    r"(?:good|bad) (?:buy|investment)|you should|investors should|"
    r"(?:share|stock) price (?:will|should))\b",
    re.IGNORECASE,
)
_LABEL = re.compile(
    r"\s*[\[(【][^\[\](){}【】]{0,30}\bE\d+\b[^\[\](){}【】]{0,60}[\])】]"
)
_BARE_LABEL = re.compile(r"\bE\d{1,2}\b")
_SHARE_PRICE = re.compile(
    r"\b(?:share|stock) prices?\b|\bprice of (?:our|its) (?:common )?stock\b",
    re.IGNORECASE,
)
_NOT_STATED = re.compile(
    r"(?:\b(?:filings?|passages?|documents?)\b.*|\bcompany\b[^.;,]{0,20})"
    r"\b(?:do|does|did) not (?:\w+ )?"
    r"(?:provide|state|say|mention|specify|disclose|report|give|contain|include)\b",
    re.IGNORECASE,
)


def clean(text: str) -> str:
    """Passage labels belong in ``refs``, not in a sentence."""
    text = " ".join(text.replace("\u2011", "-").split())
    return re.sub(r"\s+([.,;%])", r"\1", _LABEL.sub("", text)).strip()


_LARGE = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+)(?:\.\d+)?[\s-](thousand|million)\b")


def readable_amounts(text: str) -> str:
    """ "$1,298,793 thousand", as a table has it, becomes "$1.30 billion"."""

    def shorten(match: re.Match[str]) -> str:
        value = float(match[1].replace(",", "")) * _UNITS[match[2]]
        for unit in ("trillion", "billion", "million"):
            if value >= _UNITS[unit]:
                return f"${value / _UNITS[unit]:.2f} {unit}"
        return match[0]

    return _LARGE.sub(shorten, text)


def says_nothing_is_stated(text: str) -> bool:
    """ "The filings do not provide ..." describes a gap; it is not a filing fact."""
    return _NOT_STATED.search(text) is not None


def unsupported_figures(text: str, sources: Sequence[str]) -> list[str]:
    """Figures in ``text`` that none of the passages prints."""
    joined = "\n".join(sources)
    allowed = allowed_percentages(percentages(joined), [joined])
    missing = [f"{v:g}%" for v in unsupported_percentages(text, allowed)]
    printed = [
        (*_parsed(match)[:2], cell_units)
        for source in sources
        for cell_units in [_cell_units(source)]
        for match in _NUMBER.finditer(source)
    ]
    for match in _NUMBER.finditer(text):
        value, scale, step = _parsed(match)
        money = text[: match.start()].rstrip().endswith("$")
        if scale == 1 and not money:
            if _is_year(match[1]) and _names_year(joined, match[1]):
                continue
            if value <= 31:
                continue
        if not any(_same(value, scale, step, *known) for known in printed):
            missing.append(match[0])
    return missing


def _cell_units(source: str) -> tuple[float, ...]:
    """What a bare table number may stand for: any unit only if none is stated."""
    stated = {_UNITS[unit.removesuffix("s")] for unit in stated_units(source)}
    return (1, *(stated or {1e3, 1e6, 1e9}))


def _parsed(match: re.Match[str]) -> tuple[float, float, float]:
    digits = match[1].rstrip(",")
    step = 0.501 * 10 ** -len(digits.partition(".")[2])
    return (
        float(digits.replace(",", "")),
        _UNITS.get(match[2] or match[3] or "", 1),
        step,
    )


def _same(
    value: float,
    scale: float,
    step: float,
    known: float,
    known_scale: float,
    cell_units: tuple[float, ...],
) -> bool:
    if scale == 1:
        # "$135-145 billion" leaves its first number without a unit.
        return value in (known, known * known_scale)
    scales = cell_units if known_scale == 1 else (known_scale,)
    return any(abs(value * scale - known * each) <= step * scale for each in scales)


def _is_year(digits: str) -> bool:
    return len(digits) == 4 and digits[:2] in ("19", "20")


def share_price_claimed(text: str, source: str) -> bool:
    """A share price effect is our reading unless a cited passage speaks of one."""
    return bool(_SHARE_PRICE.search(text)) and not _SHARE_PRICE.search(source)


def _names_year(source: str, year: str) -> bool:
    """Printed as 2026, or as "Q4 26" and "FY 26"."""
    return re.search(rf"\b{year}\b|\b(?:FY|Q[1-4])\s?{year[2:]}\b", source) is not None


def wording_problems(text: str) -> list[str]:
    if " | " in text:
        return ["write a sentence instead of copying a table"]
    problems = [f'"{move}" has the direction wrong' for move in reversed_moves(text)]
    if _BARE_LABEL.search(text):
        problems.append("write what a passage says, not its label")
    if _ADVICE.search(text):
        problems.append("no advice, valuation or share price forecast")
    return problems
