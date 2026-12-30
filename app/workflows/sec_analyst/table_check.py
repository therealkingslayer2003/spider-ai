"""Does a figure come from the row and period the sentence talks about?

``checks.py`` proves a figure is printed in a cited passage. It cannot tell that the
figure is last year's, or the whole company's instead of one product's. Labelled table
rows can: each number stands beside its row name and column heading.

A fact is questioned only on positive evidence. A figure that a cited passage also
states in a sentence, or in a table without labels, is left alone.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.workflows.sec_analyst.checks import (
    amounts,
    cell_units_of,
    same_amount,
    unsupported_figures,
    worked_out_percentage,
)
from app.workflows.sec_analyst.table_figures import period_lengths, table_cells

_PERCENT = re.compile(r"(?<![\d.,])(\d[\d,]*(?:\.\d+)?)[\s)]*(?:%|percent\b)")
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_FISCAL = re.compile(r"\bfiscal\b|\bFY", re.IGNORECASE)
_EARLIER = re.compile(
    r"\b(?:year[- ]earlier|year ago|(?:prior|previous|last|preceding)[ -]"
    r"(?:year|period|quarter)|same (?:period|quarter|three|nine)|year[- ]over[- ]year|"
    r"earlier|beginning|opening)\b",
    re.IGNORECASE,
)
# One measure at two times: "from 17.0% to 18.5%", "18.5%, against 17.0% a year ago".
_OVER_TIME = re.compile(
    r"\bfrom\b.*\bto\b|\b(?:up|down|higher|lower) (?:from|than)\b.*\b(?:19|20)\d{2}\b|"
    r"\b(?:up|down|rose|fell|increased|decreased)\b.*\bfrom\b|"
    r"\b(?:compared|versus|vs|against)\b.*(?:earlier|\bago\b|same (?:period|quarter)|"
    r"(?:prior|previous|last) (?:year|period|quarter))",
    re.IGNORECASE,
)
_WORD = re.compile(r"[a-z]{3,}")
_COMMON_WORDS = {"and", "the", "for", "from", "with", "per", "net", "total", "other"}


@dataclass(frozen=True)
class _Figure:
    text: str
    start: int
    percent: bool
    value: float
    scale: float
    step: float


@dataclass(frozen=True)
class _Cell:
    row: str
    label: str
    percent: bool
    figures: tuple[_Figure, ...]
    units: tuple[float, ...]


def _figures(text: str) -> list[_Figure]:
    found = []
    for match in _PERCENT.finditer(text):
        digits = match[1].replace(",", "")
        step = 0.501 * 10 ** -len(digits.partition(".")[2])
        found.append(
            _Figure(f"{match[1]}%", match.start(), True, float(digits), 1, step)
        )
    # Years, days and small counts are not worth a table lookup.
    return found + [
        _Figure(item.text, item.start, False, item.value, item.scale, item.step)
        for item in amounts(text)
        if not item.year
    ]


def _cells(source: str) -> tuple[list[_Cell], str]:
    """The labelled table numbers of a passage, and its other lines."""
    units = cell_units_of(source)
    rows, prose = table_cells(source)
    cells = []
    for cell in (cell for row in rows for cell in row):
        numbers = [
            _Figure(
                match[0],
                0,
                cell.percent,
                float(match[0].replace(",", "")),
                1,
                0.501 * 10 ** -len(match[0].partition(".")[2]),
            )
            for match in re.finditer(r"\d[\d,]*(?:\.\d+)?", cell.text)
        ]
        cells.append(_Cell(cell.row, cell.label, cell.percent, tuple(numbers), units))
    return cells, prose


def _matches(figure: _Figure, cell: _Cell) -> bool:
    for known in cell.figures:
        if figure.percent != known.percent:
            continue
        if figure.percent:
            # "(18)%" does not print 18.0%.
            if known.step <= figure.step and (
                abs(figure.value - known.value) <= figure.step
            ):
                return True
        elif same_amount(
            figure.value, figure.scale, figure.step, known.value, 1, cell.units
        ):
            return True
    return False


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower())) - _COMMON_WORDS


def _period_problem(text: str, figure: _Figure, found: Sequence[_Cell]) -> str | None:
    if _EARLIER.search(text):
        return None
    where = f'{figure.text} is printed under "{found[0].label}"'
    years = set(_YEAR.findall(text))
    if (
        years
        and not _FISCAL.search(text)
        and all(
            (label_years := set(_YEAR.findall(cell.label))) and not label_years & years
            for cell in found
        )
    ):
        return f"{where}, not {' or '.join(sorted(years))}"
    lengths = period_lengths(text)
    if lengths and all(
        (label_lengths := period_lengths(cell.label)) and not label_lengths & lengths
        for cell in found
    ):
        return f"{where}, not for {' or '.join(sorted(lengths))}"
    return None


def _closer_row(
    text: str,
    figure: _Figure,
    found: Sequence[_Cell],
    cells: Sequence[_Cell],
    used: set[str],
) -> str | None:
    """A row for the same period that fits the words before the figure better.

    Better means it names more of them, or as many without covering more than the
    fact speaks of ("automotive" against "automotive and services").
    """
    before = _words(text[: figure.start])
    said = _words(text)
    better: list[tuple[int, int, str]] = []
    for cell in cells:
        if cell.row in used or not any(
            cell.label == own.label and cell.percent == figure.percent for own in found
        ):
            continue
        row = _words(cell.row)
        named = row & before
        if all(
            (own_named := (own := _words(mine.row)) & before)
            and (
                own_named < named
                or (len(named) > 1 and own_named == named and row < own - (said - row))
            )
            for mine in found
        ):
            better.append((-len(named), len(row), cell.row))
    return min(better)[2] if better else None


def _same_length(first: Sequence[_Cell], second: Sequence[_Cell]) -> bool:
    """Whether the two may cover equally long periods; a quarter is no nine months."""
    return any(
        not (a := period_lengths(one.label))
        or not (b := period_lengths(other.label))
        or a & b
        for one in first
        for other in second
    )


def table_problems(
    text: str,
    sources: Sequence[str],
    supplied: Sequence[str] = (),
    answer: str = "",
) -> list[str]:
    """Figures the cited tables print for another row or period.

    ``supplied`` holds every passage the model was given: a long table is split, and
    the row it should have used may be in a passage it did not cite. ``answer`` is the
    whole answer, which may give the two figures a percentage is worked out from.
    """
    cells: list[_Cell] = []
    prose: list[str] = []
    for source in sources:
        found, rest = _cells(source)
        cells += found
        prose.append(rest)
    located = []
    problems = []
    for figure in _figures(text):
        shown = figure.text if figure.percent else f"${figure.text}"
        if not unsupported_figures(shown, prose):
            continue
        if found := [cell for cell in cells if _matches(figure, cell)]:
            located.append((figure, found))
        elif (
            figure.percent
            and cells
            and not worked_out_percentage(
                text, figure.value, figure.step, sources, answer
            )
        ):
            problems.append(f"{figure.text} is not printed in the cited passages")
    rows = [*cells, *(cell for source in supplied for cell in _cells(source)[0])]
    used = {cell.row for _, found in located for cell in found}
    # Another filing may print the same amount under a longer name. A percentage has
    # too few digits to say so.
    for figure, _ in located:
        if not figure.percent:
            used |= {cell.row for cell in rows if _matches(figure, cell)}
    for figure, found in located:
        if problem := _period_problem(text, figure, found):
            problems.append(problem)
        elif row := _closer_row(text, figure, found, rows, used):
            problems.append(
                f'{figure.text} is in the row "{found[0].row}", not "{row}"'
            )
    for percent in (True, False):
        pair = [item for item in located if item[0].percent is percent]
        if len(pair) == 2 and _OVER_TIME.search(text):
            (first, in_first), (second, in_second) = pair
            names = [{cell.row.casefold() for cell in item[1]} for item in pair]
            if not names[0] & names[1]:
                problems.append(
                    f'{first.text} is in the row "{in_first[0].row}" but '
                    f'{second.text} is in the row "{in_second[0].row}"'
                )
            elif not _same_length(in_first, in_second):
                problems.append(
                    f'{first.text} is for "{in_first[0].label}" but '
                    f'{second.text} is for "{in_second[0].label}"'
                )
    return problems
