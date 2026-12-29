"""Every figure in an answer must be printed in the passages it cites.

Percentages are compared with percentages. Other numbers match a printed one after
rounding, and a table cell may stand for thousands, millions or billions, because its
unit sits in a header. A year must be named too, so a guessed due date is caught. Plain
numbers up to 31 (days, months, "FY 26") are left alone, and so are names such as "3M".

Labelled tables support two things they do not print: the "%" of a percentage column,
and the change between two periods of one row, as an amount or a percentage, which code
works out itself. So does a sentence that gives both figures: "from 3.7 to 6.0 billion".
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import pairwise

from app.agents.asset_thesis.numeric_check import (
    allowed_percentages,
    percentages,
    reversed_moves,
    unsupported_percentages,
)
from app.agents.sec_analyst.table_figures import (
    RowChange,
    percent_change,
    period_lengths,
    row_changes,
    table_percentages,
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
# The number is taken whole ("*+", "?+"): "68.2%" must not be read as a plain 68.
NUMBER = re.compile(
    r"(?<![\w.,])(\d[\d,]*+(?:\.\d+)?+)"
    r"(?:[\s-]?(thousand|million|billion|trillion)\b|([KMBT])\b)?"
    r"(?!\s?(?:%|percent\b))"
)
_ROSE = re.compile(
    r"\b(?:increas\w*|rose|rise|grew|grow\w*|up|higher|climbed|gain\w*|more)\b",
    re.IGNORECASE,
)
_FELL = re.compile(
    r"\b(?:decreas\w*|fell|fall|declin\w*|down|lower|drop\w*|less|reduc\w*)\b",
    re.IGNORECASE,
)
_CHANGED = re.compile(r"\b(?:change\w*|difference)\b", re.IGNORECASE)
# "This represents", "The increase was": the sentence before says what moved.
_REFERS_BACK = re.compile(
    r"(?:thus|overall|so|therefore)?,?\s*(?:this|that|it|the\s+(?:\S+\s+){0,2}?"
    r"(?:increase|decrease|change|rise|fall|decline|drop|growth|difference"
    r"|balance))\b",
    re.IGNORECASE,
)
_FROM = re.compile(r"\bfrom\s+\$?\s?$", re.IGNORECASE)
_TO = re.compile(r"\A[^.;,]{0,60}\bto\s+\$?\s?$", re.IGNORECASE)
_FISCAL = re.compile(r"\b(?:fiscal|FY)\b", re.IGNORECASE)
_FISCAL_YEAR = re.compile(r"\b(?:fiscal(?: years?)?|FY)\s*$", re.IGNORECASE)
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_PERIOD_END = re.compile(r"\A[^\n]*?\b(\d{4})-\d{2}-\d{2}\b")
_WORD = re.compile(r"[a-z]{3,}")
_COMMON_WORDS = {"and", "the", "for", "from", "with", "per", "net", "total", "other"}
# "the margin was -322 basis points": that is how far it moved, not where it stands.
_CHANGE_AS_LEVEL = re.compile(
    r"\bmargins?\b[^.;]*?\b(?:was|were|is|are|at|to|reached)\s+"
    r"(?:about |approximately |around )?[-\u2013\u2212(]?\s?\d[\d,.]*\)?[\s-]?"
    r"(?:bps?|basis points)\b"
    r"(?!\s+(?:lower|higher|below|above|better|worse|less|more))",
    re.IGNORECASE,
)
_CHANGE_NAMED = re.compile(r"\b(?:change|decline|decrease|increase)\b", re.IGNORECASE)
# "Q3-2026", "Q4 25", "3Q26", "third quarter of fiscal 2026"
_QUARTER_OF_YEAR = re.compile(
    r"\b(?:Q[1-4]|[1-4]Q)[\s-]?(?:FY\s?)?'?(?:20)?(\d{2})\b|"
    r"\bquarter (?:of |ended )?(?:fiscal )?(?:year )?20(\d{2})\b",
    re.IGNORECASE,
)
_PART_OF_YEAR = re.compile(
    r"\bquarter|\bQ[1-4]\b|\b[1-4]Q|\bmonths?\b|\bhalf\b|"
    r"\b(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December)\b",
    re.IGNORECASE,
)
_WHOLE_YEAR = re.compile(r"\b(?:FY\s?(?:20)?|20)(\d{2})\b")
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


@dataclass(frozen=True)
class Amount:
    text: str
    start: int
    value: float
    scale: float
    step: float
    money: bool
    year: bool


def amounts(text: str) -> Iterator[Amount]:
    """The numbers of a sentence that need a source, percentages aside."""
    for match in NUMBER.finditer(text):
        value, scale, step = parsed(match)
        money = text[: match.start()].rstrip().endswith("$")
        # "3M" is a company and "10K" a form; an amount has a "$" or is written out.
        named = match[3] is not None and value <= 31 and value.is_integer()
        if not money and (named or (scale == 1 and value <= 31)):
            continue
        year = scale == 1 and not money and is_year(match[1])
        yield Amount(match[0], match.start(), value, scale, step, money, year)


def unsupported_figures(
    text: str, sources: Sequence[str], shown: str = ""
) -> list[str]:
    """Figures in ``text`` that none of the passages supports.

    ``shown`` is the rest of the answer: a change may be worked out from two figures
    that another of its sentences gives.
    """
    joined = "\n".join(sources)
    in_tables = [value for source in sources for value in table_percentages(source)]
    allowed = allowed_percentages([*percentages(joined), *in_tables], [joined])
    missing = [
        f"{value:g}%"
        for value in unsupported_percentages(text, allowed)
        if not worked_out_percentage(text, value, _step(f"{value:g}"), sources, shown)
    ]
    printed = [
        (*parsed(match)[:2], cell_units)
        for source in sources
        for cell_units in [cell_units_of(source)]
        for match in NUMBER.finditer(source)
    ]
    for item in amounts(text):
        if item.year:
            fiscal = _FISCAL_YEAR.search(text[: item.start]) is not None
            if any(_names_year(source, item.text, fiscal) for source in sources):
                continue
        if any(
            same_amount(item.value, item.scale, item.step, *known) for known in printed
        ):
            continue
        if not item.year and _worked_out_amount(text, item, sources, shown):
            continue
        missing.append(item.text)
    return missing


def _worked_out_amount(
    text: str, item: Amount, sources: Sequence[str], shown: str
) -> bool:
    """ "Cash rose by $145 million", when the row prints $16,253 and $16,398."""
    return any(
        same_amount(item.value, item.scale, item.step, change.amount, 1, units)
        for change, units in _changes_told(text, sources, shown)
    ) or any(
        abs(abs(new - old) - item.value * item.scale) <= item.step * item.scale
        for old, new in _from_to(text)
    )


def worked_out_percentage(
    text: str, value: float, step: float, sources: Sequence[str], shown: str = ""
) -> bool:
    """ "Net income grew 7.9%", when the row prints 19,881 and 21,448."""
    pairs = [(c.old, c.new) for c, _ in _changes_told(text, sources, shown)]
    return any(
        (moved := percent_change(old, new)) is not None and abs(moved - value) <= step
        for old, new in [*pairs, *_from_to(text)]
    )


def _changes_told(
    text: str, sources: Sequence[str], shown: str
) -> Iterator[tuple[RowChange, tuple[float, ...]]]:
    """Changes of table rows that the sentence can mean, with the table's units.

    It must say that something changed, agree with the direction, the years and the
    length of the period, and name the row. If the answer gives both figures, one word
    of the row or "The increase was" is enough: "The stake grew by" the difference of
    two other figures is wrong.
    """
    rose, fell = _ROSE.search(text) is not None, _FELL.search(text) is not None
    if not (rose or fell or _CHANGED.search(text)):
        return
    said = _words(text)
    named = set() if _FISCAL.search(text) else set(_YEAR.findall(text))
    lengths = period_lengths(text)
    given = [item for item in amounts(f"{text}\n{shown}") if not item.year]
    refers_back = _REFERS_BACK.match(text) is not None
    for source in sources:
        units = cell_units_of(source)
        for change in row_changes(source):
            row = _words(change.row)
            named_row = row and 2 * len(row & said) >= len(row)
            both_given = (refers_back or row & said) and all(
                any(
                    same_amount(i.value, i.scale, i.step, abs(figure), 1, units)
                    for i in given
                )
                for figure in (change.old, change.new)
            )
            if not (named_row or both_given):
                continue
            if change.fell is not None and rose != fell and change.fell != fell:
                continue
            if named and not (
                set(change.years) <= named
                if len(named) > 1
                else change.years[1] in named
            ):
                continue
            if lengths and change.lengths and not lengths & change.lengths:
                continue
            yield change, units


def _from_to(text: str) -> Iterator[tuple[float, float]]:
    """The two figures of "rose from $3.7 billion in 2021 to $6.0 billion in 2022".

    They need a source of their own, so the change between them needs none. One that
    contradicts its verb is no change.
    """
    figures = [item for item in amounts(text) if not item.year]
    rose, fell = _ROSE.search(text) is not None, _FELL.search(text) is not None
    for first, second in pairwise(figures):
        before = text[: first.start]
        between = text[first.start + len(first.text) : second.start]
        if not (_FROM.search(before) and _TO.search(between)):
            continue
        old, new = first.value * first.scale, second.value * second.scale
        if rose == fell or (new < old) == fell:
            yield old, new


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower())) - _COMMON_WORDS


def quarter_problems(text: str, sources: Sequence[str]) -> list[str]:
    """A quarter's figure given for a whole year.

    Results slides are filed as loose text, "Q2-2026 Q3-2026 YoY ... -322 bp", without
    columns to label. If every cited passage that prints the figure knows the year only
    by its quarters, the figure is not the year's.
    """
    years = set(_WHOLE_YEAR.findall(text))
    if not years or _PART_OF_YEAR.search(text):
        return []
    problems = []
    for shown in _shown_figures(text):
        printed = [s for s in sources if not unsupported_figures(shown, [s])]
        if printed and all(_only_quarters(source, years) for source in printed):
            problems.append(f"{shown} is printed for a quarter, not for the whole year")
    return problems


def _shown_figures(text: str) -> list[str]:
    return [
        f"{'$' if item.money else ''}{item.text}"
        for item in amounts(text)
        if not item.year
    ] + [f"{value:g}%" for value in percentages(text)]


def _only_quarters(source: str, years: set[str]) -> bool:
    quarters = {a or b for a, b in _QUARTER_OF_YEAR.findall(source)}
    whole = set(_WHOLE_YEAR.findall(_QUARTER_OF_YEAR.sub(" ", source)))
    return bool(years & quarters) and not years & whole


def cell_units_of(source: str) -> tuple[float, ...]:
    """What a bare table number may stand for: any unit only if none is stated."""
    stated = {_UNITS[unit.removesuffix("s")] for unit in stated_units(source)}
    return (1, *(stated or {1e3, 1e6, 1e9}))


def parsed(match: re.Match[str]) -> tuple[float, float, float]:
    digits = match[1].rstrip(",")
    return (
        float(digits.replace(",", "")),
        _UNITS.get(match[2] or match[3] or "", 1),
        _step(digits),
    )


def _step(digits: str) -> float:
    """Half of the last digit shown: how far rounding may have moved it."""
    return 0.501 * 10 ** -len(digits.partition(".")[2])


def same_amount(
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


def is_year(digits: str) -> bool:
    return len(digits) == 4 and digits[:2] in ("19", "20")


def share_price_claimed(text: str, source: str) -> bool:
    """A share price effect is our reading unless a cited passage speaks of one."""
    return bool(_SHARE_PRICE.search(text)) and not _SHARE_PRICE.search(source)


def _names_year(source: str, year: str, fiscal: bool) -> bool:
    """Printed as 2026, or as "Q4 26" and "FY 26".

    A fiscal year may carry the number of the year before or after its dates: July 2023
    is fiscal 2024 for one company, and January 2023 fiscal 2022 for another. So it is
    also named by the end of the period the filing covers.
    """
    if re.search(rf"\b{year}\b|\b(?:FY|Q[1-4])\s?{year[2:]}\b", source):
        return True
    end = _PERIOD_END.match(source) if fiscal else None
    return end is not None and abs(int(end[1]) - int(year)) <= 1


def wording_problems(text: str) -> list[str]:
    if " | " in text:
        return ["write a sentence instead of copying a table"]
    problems = [f'"{move}" has the direction wrong' for move in reversed_moves(text)]
    if _BARE_LABEL.search(text):
        problems.append("write what a passage says, not its label")
    level = _CHANGE_AS_LEVEL.search(text)
    if level and not _CHANGE_NAMED.search(text[: level.end()]):
        problems.append(
            "basis points say how much a margin moved, not what it is: write that it "
            "rose or fell by that much"
        )
    if _ADVICE.search(text):
        problems.append("no advice, valuation or share price forecast")
    return problems
