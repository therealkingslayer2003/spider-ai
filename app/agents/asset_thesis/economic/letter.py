"""Numbers only the results letter has: operating measures and the outlook.

Order volumes, buyers, or management's forecast are not in the SEC's structured
data, so a model reads them from the letter. It only copies: every number must be
printed in the passage it cites, and code does the arithmetic (a "plus or minus
3%" range, the trend between two letters, forecast against result).
"""

import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from app.agents.asset_thesis.economic.references import ReferenceBook
from app.agents.asset_thesis.economic.trends import Trends
from app.agents.asset_thesis.economic.words import money, per_share, quarter_name
from app.domain.schemas.economic_thesis import OutlookCheck, OutlookItem, Text

Scale = Literal["none", "thousand", "million", "billion", "trillion"]
_SCALE = {
    "none": 1.0,
    "thousand": 1e3,
    "million": 1e6,
    "billion": 1e9,
    "trillion": 1e12,
}
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_EXTRA_WEEK = re.compile(r"(?:additional|extra|14th|53rd) week|1?4-week|53-week")
# The statements already give these, and their changes are often in points.
_STATEMENT = re.compile(
    r"\b(?:revenues?|income|earnings|eps|margin|expenses?|ebitda|profit|tax|loss|"
    r"cash flows?|r&d|mg&a|opex)\b",
    re.IGNORECASE,
)
_KINDS = {
    "revenue": "Revenue",
    "gross_margin": "Gross margin",
    "operating_margin": "Operating margin",
    "eps": "Earnings per share",
}
_FILLER = {"total", "net", "the", "of", "and", "growth", "consolidated", "reported"}


class MeasureDraft(BaseModel):
    name: Text
    value: float | None
    scale: Scale
    unit: Literal["USD", "count", "percent"]
    change_percent: float | None
    compared_with: Literal["year_ago", "quarter_ago", "not_stated"]
    ref: Text


class OutlookDraft(BaseModel):
    measure: Text
    kind: Literal["revenue", "gross_margin", "operating_margin", "eps", "other"]
    adjusted: bool
    quarter: Literal[1, 2, 3, 4] | None
    fiscal_year: int
    value: float
    range_end: float | None
    plus_minus: float | None
    plus_minus_unit: Literal["percent", "basis_points"] | None
    scale: Scale
    unit: Literal["USD", "USD_per_share", "percent"]
    ref: Text


class LetterDraft(BaseModel):
    measures: list[MeasureDraft] = Field(max_length=10)
    outlook: list[OutlookDraft] = Field(max_length=10)


@dataclass(frozen=True)
class Measure:
    """An operating measure now, and its growth one letter earlier."""

    name: str
    value: float | None
    unit: str
    change: float | None
    prior_change: float | None
    refs: tuple[str, ...]


@dataclass(frozen=True)
class Outlook:
    item: OutlookItem
    kind: str
    quarter: int | None
    fiscal_year: int
    adjusted: bool
    extra_week: bool


@dataclass
class LetterFigures:
    measures: list[Measure] = field(default_factory=list)
    outlook: list[Outlook] = field(default_factory=list)
    checks: list[OutlookCheck] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def letter_problems(draft: LetterDraft, book: ReferenceBook) -> list[str]:
    """Numbers the cited passage does not print, for one informative retry."""
    problems = []
    for row in [*draft.measures, *draft.outlook]:
        name = row.name if isinstance(row, MeasureDraft) else row.measure
        missing = _unprinted(row, book)
        if missing:
            problems.append(f"'{name}': {missing} is not printed in {row.ref}")
    return problems


def letter_figures(
    current: LetterDraft,
    prior: LetterDraft | None,
    book: ReferenceBook,
    trends: Trends,
) -> LetterFigures:
    result = LetterFigures()
    earlier = [m for m in prior.measures if not _unprinted(m, book)] if prior else []
    seen: set[frozenset[str]] = set()
    for row in current.measures:
        if _key(row.name) in seen or _STATEMENT.search(row.name):
            continue
        missing = _unprinted(row, book)
        if missing:
            result.notes.append(f"letter: dropped '{row.name}' ({missing} not found)")
            continue
        seen.add(_key(row.name))
        before = _match(row, earlier)
        # "up 7%" copied into both fields is a change, not a level.
        level = None if row.value == row.change_percent else row.value
        # A rate moves in points, which a letter may print as "50" basis points.
        is_rate = row.unit == "percent"
        result.measures.append(
            Measure(
                name=row.name,
                value=None if level is None else level * _SCALE[row.scale],
                unit=row.unit,
                change=None if is_rate else row.change_percent,
                prior_change=before.change_percent if before and not is_rate else None,
                refs=(row.ref, *([before.ref] if before else [])),
            )
        )
    result.outlook = _outlook(current, book, result.notes)
    if prior:
        for item in _outlook(prior, book, result.notes):
            check = _check(item, result.measures, trends)
            if check is not None:
                result.checks.append(check)
    return result


def _unprinted(row: MeasureDraft | OutlookDraft, book: ReferenceBook) -> str | None:
    reference = book.get(row.ref)
    if reference is None:
        return f"reference {row.ref}"
    printed = {float(n.replace(",", "")) for n in _NUMBER.findall(reference.text)}
    numbers = (
        [row.value, row.change_percent]
        if isinstance(row, MeasureDraft)
        else [row.value, row.range_end, row.plus_minus]
    )
    for number in numbers:
        if number is not None and abs(number) not in printed:
            return f"{number:g}"
    return None


def _match(row: MeasureDraft, earlier: list[MeasureDraft]) -> MeasureDraft | None:
    """The same measure in the previous letter, with the same comparison."""
    wanted = _key(row.name)
    return next(
        (
            m
            for m in earlier
            if _key(m.name) == wanted
            and m.compared_with == row.compared_with
            and m.change_percent is not None
        ),
        None,
    )


def _key(name: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z]+", name.lower())) - _FILLER


def _outlook(
    draft: LetterDraft, book: ReferenceBook, notes: list[str]
) -> list[Outlook]:
    result = []
    for row in draft.outlook:
        missing = _unprinted(row, book)
        end = row.value if row.range_end is None else row.range_end
        if "tax" in row.measure.lower():
            continue
        if missing or row.value > end:
            notes.append(f"letter: dropped outlook '{row.measure}' ({missing})")
            continue
        size = 1.0 if row.unit == "percent" else _SCALE[row.scale]
        low, high = row.value * size, end * size
        if row.plus_minus and row.plus_minus_unit == "basis_points":
            low, high = low - row.plus_minus / 100, high + row.plus_minus / 100
        elif row.plus_minus:
            low *= 1 - row.plus_minus / 100
            high *= 1 + row.plus_minus / 100
        period = (
            f"Q{row.quarter} FY{row.fiscal_year}"
            if row.quarter
            else (f"FY{row.fiscal_year}")
        )
        reference = book.get(row.ref)
        result.append(
            Outlook(
                item=OutlookItem(
                    measure=_outlook_name(row),
                    period=period,
                    low=low,
                    high=high,
                    unit="USD_per_share" if row.kind == "eps" else row.unit,
                    refs=[row.ref],
                ),
                kind=row.kind,
                quarter=row.quarter,
                fiscal_year=row.fiscal_year,
                adjusted=row.adjusted,
                extra_week=bool(
                    reference and _EXTRA_WEEK.search(reference.text.lower())
                ),
            )
        )
    return result


def _outlook_name(row: OutlookDraft) -> str:
    name = _KINDS.get(row.kind, row.measure.replace("_", " "))
    return f"{name} (adjusted)" if row.adjusted and row.kind in _KINDS else name


def _check(
    outlook: Outlook, measures: list[Measure], trends: Trends
) -> OutlookCheck | None:
    """Last letter's forecast for the quarter that has now been reported."""
    if trends.latest is None or trends.year_end is None:
        return None
    if outlook.item.period != quarter_name(trends.latest, trends.year_end):
        return None
    actual: float | None = None
    refs = list(outlook.item.refs)
    revenue = trends.history.get("revenue", "quarter", trends.latest)
    if outlook.kind == "revenue" and revenue is not None:
        actual = revenue.value
    elif outlook.kind == "gross_margin" and not outlook.adjusted and revenue:
        gross = trends.history.get("gross_profit", "quarter", trends.latest)
        actual = gross.value / revenue.value * 100 if gross else None
    elif outlook.kind == "other":
        wanted = _key(outlook.item.measure)
        found = next(
            (m for m in measures if _key(m.name) == wanted and m.value is not None),
            None,
        )
        if found is not None and (found.unit == "percent") == (
            outlook.item.unit == "percent"
        ):
            actual = found.value
            refs += found.refs[:1]
    if actual is None:
        return None
    # Compared as printed: 43.04% against a forecast of 43.0% is on target.
    low, high = outlook.item.low, outlook.item.high
    slack = 0.05 if outlook.item.unit == "percent" else 0.001 * high
    result: Literal["above", "within", "below"] = "within"
    if actual > high + slack:
        result = "above"
    elif actual < low - slack:
        result = "below"
    unit = outlook.item.unit
    return OutlookCheck(
        text=(
            f"{outlook.item.measure} in {outlook.item.period}: management had expected "
            f"{amount_range(outlook.item)}; it was {amount(actual, unit)}."
        ),
        result=result,
        refs=refs,
    )


def amount(value: float, unit: str) -> str:
    if unit == "percent":
        return f"{value:.1f}%"
    return per_share(value) if unit == "USD_per_share" else money(value)


def amount_range(item: OutlookItem) -> str:
    low, high = amount(item.low, item.unit), amount(item.high, item.unit)
    return low if low == high else f"{low} to {high}"


def letter_facts(
    figures: LetterFigures, book: ReferenceBook
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Measures and outlook as numbered sentences, like every other figure."""
    measures = []
    for m in figures.measures:
        parts = []
        if m.value is not None:
            parts.append(_measured(m.value, m.unit))
        if m.change is not None:
            parts.append(f"{m.change:+g}%")
        if m.prior_change is not None:
            parts.append(f"after {m.prior_change:+g}% the quarter before")
        if parts:
            text = f"{m.name}: {', '.join(parts)}."
            measures.append((book.figure(text, book.sources(m.refs)), text))
    outlook = []
    for o in figures.outlook:
        week = " That period has an extra week." if o.extra_week else ""
        text = f"{o.item.measure}, {o.item.period}: {amount_range(o.item)}.{week}"
        outlook.append((book.figure(text, book.sources(o.item.refs)), text))
    for check in figures.checks:
        text = f"{check.text} That is {check.result} the forecast."
        outlook.append((book.figure(text, book.sources(check.refs)), text))
    return measures, outlook


def _measured(value: float, unit: str) -> str:
    if unit == "percent":
        return f"{value:g}%"
    text = money(value)
    return text if unit == "USD" else text.replace("$", "")
