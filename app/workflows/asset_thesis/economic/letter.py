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

from app.domain.schemas.economic_thesis import OutlookCheck, OutlookItem, Text
from app.workflows.asset_thesis.economic.printed import (
    SCALE,
    Scale,
    in_text,
    printed_amount,
)
from app.workflows.asset_thesis.economic.references import ReferenceBook
from app.workflows.asset_thesis.economic.trends import Trends
from app.workflows.asset_thesis.economic.words import money, per_share, quarter_name

_EXTRA_WEEK = re.compile(r"(?:additional|extra|14th|53rd) week|1?4-week|53-week")
# The statements already give these, and their changes are often in points.
_STATEMENT = re.compile(
    r"\b(?:revenues?|income|earnings|eps|margin|expenses?|ebitda|profit|tax|loss|"
    r"cash flows?|cffo|cash from operations|operating activities|"
    r"r&d|mg&a|opex|capex|capital expenditures?|repurchases?|"
    r"repurchased|dividends?|debt|return on|commitments?|guarantees?|agreements?|"
    r"investments?|leases?)\b",
    re.IGNORECASE,
)
_KINDS = {
    "revenue": "Revenue",
    "gross_margin": "Gross margin",
    "operating_margin": "Operating margin",
    "eps": "Earnings per share",
}
# "GMS" filed under revenue would be checked against revenue and look like a miss.
_KIND_WORDS = {
    "revenue": re.compile(r"\brevenues?\b|\bnet sales\b", re.IGNORECASE),
    "gross_margin": re.compile(r"\bgross\b.*\bmargin\b", re.IGNORECASE),
    "operating_margin": re.compile(r"\bmargin\b", re.IGNORECASE),
    "eps": re.compile(r"\bshare\b|\beps\b", re.IGNORECASE),
}
_TAKE_RATE = re.compile(r"\btake[- ]rate\b", re.IGNORECASE)
_FILLER = {"total", "net", "the", "of", "and", "growth", "consolidated", "reported"}


class MeasureDraft(BaseModel):
    name: Text
    value: float | None
    scale: Scale
    unit: Literal["USD", "count", "percent"]
    counted: Text | None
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


class MeasuresDraft(BaseModel):
    measures: list[MeasureDraft] = Field(max_length=10)


class OutlooksDraft(BaseModel):
    outlook: list[OutlookDraft] = Field(max_length=10)


class LetterDraft(BaseModel):
    """Both halves; they are copied separately, so a retry cannot lose one."""

    measures: list[MeasureDraft]
    outlook: list[OutlookDraft]


@dataclass(frozen=True)
class Measure:
    """An operating measure now, and its growth one letter earlier."""

    name: str
    value: float | None
    unit: str
    counted: str | None
    change: float | None
    prior_change: float | None
    prior_value: float | None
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


def anchored[T: MeasuresDraft | OutlooksDraft](
    draft: T, refs: list[str], book: ReferenceBook
) -> T:
    """Point each row at the passage that prints it, if the model named another."""
    if isinstance(draft, MeasuresDraft):
        rows = [_anchored(row, row.name, refs, book) for row in draft.measures]
        return draft.model_copy(update={"measures": rows})
    rows = [
        _of_its_column(_anchored(row, row.measure, refs, book), book)
        for row in draft.outlook
    ]
    return draft.model_copy(update={"outlook": rows})


def merged(drafts: list[MeasuresDraft], book: ReferenceBook) -> list[MeasureDraft]:
    """The last answer, plus good rows an earlier answer had and the retry lost."""
    rows = [row for draft in reversed(drafts) for row in draft.measures]
    return [
        row
        for row in rows
        if not _STATEMENT.search(row.name)
        and not _unprinted(_without_unprinted_change(row, book), book)
    ]


def _anchored[R: MeasureDraft | OutlookDraft](
    row: R, name: str, refs: list[str], book: ReferenceBook
) -> R:
    if not _unprinted(row, book):
        return row
    wanted = _key(name)
    for ref in refs:
        found = row.model_copy(update={"ref": ref})
        item = book.get(ref)
        if item and wanted <= _key(item.text) and not _unprinted(found, book):
            return found
    return row


def letter_problems(
    draft: LetterDraft | MeasuresDraft | OutlooksDraft, book: ReferenceBook
) -> list[str]:
    """Numbers the cited passage does not print, for one informative retry."""
    problems = []
    measures = [] if isinstance(draft, OutlooksDraft) else draft.measures
    outlook = [] if isinstance(draft, MeasuresDraft) else draft.outlook
    for row in [*measures, *outlook]:
        name = row.name if isinstance(row, MeasureDraft) else row.measure
        missing = _unprinted(row, book)
        if missing:
            problems.append(f"'{name}': {missing} is not printed in {row.ref}")
        elif isinstance(row, OutlookDraft) and _two_columns(row, book):
            problems.append(
                f"'{name}': {row.value:g} and {row.range_end:g} are in two columns, "
                "one per period; copy each column as its own row with its own quarter"
            )
        elif isinstance(row, OutlookDraft) and _quarter_unnamed(row, book):
            problems.append(
                f"'{name}': {row.ref} forecasts a quarter, not the full year; give "
                "its quarter"
            )
    lines = [m.name for m in measures if _STATEMENT.search(m.name)]
    # With enough real measures left, dropping these costs less than a retry.
    if lines and len(measures) - len(lines) < 3:
        problems.append(
            f"{', '.join(lines)}: the financial statements give these; list volumes, "
            "customers, units, production, or selling prices instead"
        )
    return problems


_QUARTER_WORDS = re.compile(
    r"\b(?:first|second|third|fourth|next)[- ]quarter\b|\bQ[1-4]\b", re.IGNORECASE
)
_YEAR_WORDS = re.compile(
    r"\bfull[- ]year\b|\bfiscal (?:year|20\d\d)\b|\bannual\b|\bFY ?(?:20)?\d\d\b",
    re.IGNORECASE,
)


_SENTENCES = re.compile(r"(?<=[.;!?])\s+(?=[A-Z•])|\n+")
_BARE_YEAR = re.compile(r"\b20\d\d\b")
_COLUMN_PERIOD = re.compile(
    r"\b(?:Q([1-4])|FY|Full[- ]Year|Fiscal(?: Year)?)\s*'?((?:20)?\d\d)\b",
    re.IGNORECASE,
)


def _quarter_unnamed(row: OutlookDraft, book: ReferenceBook) -> bool:
    """An outlook given for a year where the letter only speaks of a quarter.

    The sentence that prints the number decides; its neighbours may forecast
    another period. A sentence that names no period takes the passage's.
    """
    reference = book.get(row.ref)
    if row.quarter is not None or reference is None:
        return False
    number = f"{row.value:g}"
    for sentence in _SENTENCES.split(reference.text):
        if not _printed(number, sentence):
            continue
        if _QUARTER_WORDS.search(sentence):
            return not _YEAR_WORDS.search(sentence)
        if _YEAR_WORDS.search(sentence) or _BARE_YEAR.search(sentence):
            return False
    text = reference.text
    return bool(_QUARTER_WORDS.search(text)) and not _YEAR_WORDS.search(text)


def _of_its_column(row: OutlookDraft, book: ReferenceBook) -> OutlookDraft:
    """Take the period from the heading above the number: "Q4 26 | FY 26".

    A row that prints the number once settles it, whatever period was copied.
    """
    reference = book.get(row.ref)
    if reference is None or "|" not in reference.text:
        return row
    heading: list[str] = []
    for line in reference.text.splitlines():
        cells = line.split("|")
        named = [c for c in cells if _COLUMN_PERIOD.search(c)]
        if len(named) >= 2:
            heading = named
            continue
        if len(cells) < 2 or not _key(row.measure.replace("_", " ")) <= _key(cells[0]):
            continue
        where = [i for i, c in enumerate(cells[1:]) if _printed(f"{row.value:g}", c)]
        if len(where) != 1 or len(cells) - 1 != len(heading):
            continue
        quarter, year = _COLUMN_PERIOD.search(heading[where[0]]).groups()
        return row.model_copy(
            update={
                "quarter": int(quarter) if quarter else None,
                "fiscal_year": 2000 + int(year[-2:]),
            }
        )
    return row


def _two_columns(row: OutlookDraft, book: ReferenceBook) -> bool:
    """A table prints Q4 and full year side by side: "~25.6% | ~25.8%"."""
    reference = book.get(row.ref)
    if reference is None or row.range_end is None or "|" not in reference.text:
        return False
    if re.search(r"\blow\b.*\bhigh\b", reference.text, re.IGNORECASE):
        return False
    low, high = f"{row.value:g}", f"{row.range_end:g}"
    for line in reference.text.splitlines():
        cells = line.split("|")
        where_low = [i for i, c in enumerate(cells) if _printed(low, c)]
        where_high = [i for i, c in enumerate(cells) if _printed(high, c)]
        if where_low and where_high and not set(where_low) & set(where_high):
            return True
    return False


def _printed(number: str, text: str) -> bool:
    return re.search(rf"(?<![\d.]){re.escape(number)}(?![\d])", text) is not None


def letter_figures(
    current: LetterDraft,
    prior: LetterDraft | None,
    book: ReferenceBook,
    trends: Trends,
) -> LetterFigures:
    result = LetterFigures()
    earlier = [
        m
        for row in (prior.measures if prior else [])
        if not _unprinted(m := _without_unprinted_change(row, book), book)
    ]
    seen: set[frozenset[str]] = set()
    for printed in current.measures:
        row = _without_unprinted_change(printed, book)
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
                value=None if level is None else level * _scale(row, book),
                unit=row.unit,
                counted=_counted(row),
                change=None if is_rate else row.change_percent,
                prior_value=(
                    before.value * _scale(before, book)
                    if before
                    and before.value not in (None, before.change_percent)
                    and _same_unit(before, row)
                    else None
                ),
                prior_change=before.change_percent
                if before and not is_rate and before.compared_with == row.compared_with
                else None,
                refs=(row.ref, *([before.ref] if before else [])),
            )
        )
    result.outlook = _once(_outlook(current, book, result.notes))
    if prior:
        for item in _outlook(prior, book, result.notes):
            check = _check(item, result.measures, trends)
            if check is not None:
                result.checks.append(check)
    return result


def _without_unprinted_change(row: MeasureDraft, book: ReferenceBook) -> MeasureDraft:
    """A table prints the amount and a bullet the change; keep what is certain."""
    if row.value is None or row.change_percent is None:
        return row
    level = row.model_copy(update={"change_percent": None})
    return level if _unprinted(row, book) and not _unprinted(level, book) else row


def _scale(row: MeasureDraft, book: ReferenceBook) -> float:
    """Gas is printed in MMCFD, which is millions, next to oil in thousands."""
    if row.unit == "percent":
        # 26.2% is never 26.2 billion percent.
        return 1.0
    reference = book.get(row.ref)
    if reference and "cubic feet" in (row.counted or "") and "MMCF" in reference.text:
        return 1e6
    return SCALE[row.scale]


def _counted(row: MeasureDraft) -> str | None:
    """What a count counts, such as barrels a day; without it 2.04 million is bare."""
    if row.unit != "count" or not row.counted or len(row.counted) > 50:
        return None
    return None if re.search(r"\d", row.counted) else row.counted.strip(" .")


def _unprinted(row: MeasureDraft | OutlookDraft, book: ReferenceBook) -> str | None:
    reference = book.get(row.ref)
    if reference is None:
        return f"reference {row.ref}"
    if not printed_amount(row.value, row.scale, row.ref, book):
        return f"{row.value:g}"
    others = (
        [row.change_percent]
        if isinstance(row, MeasureDraft)
        else [row.range_end, row.plus_minus]
    )
    for number in others:
        if number is not None and not in_text(number, row.scale, reference.text):
            return f"{number:g}"
    return None


def _same_unit(before: MeasureDraft, row: MeasureDraft) -> bool:
    """The same name and scale mean the same unit; production is never 4,070%."""
    if before.unit == row.unit:
        return True
    return before.scale == row.scale != "none" and "percent" in (before.unit, row.unit)


def _match(row: MeasureDraft, earlier: list[MeasureDraft]) -> MeasureDraft | None:
    """The same measure in the previous letter, best with the same comparison."""
    same = [m for m in earlier if _key(m.name) == _key(row.name)]
    return next(
        (m for m in same if m.compared_with == row.compared_with),
        same[0] if same else None,
    )


def _key(name: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z]+", name.lower())) - _FILLER


def _outlook(
    draft: LetterDraft, book: ReferenceBook, notes: list[str]
) -> list[Outlook]:
    result: list[Outlook] = []
    for row in draft.outlook:
        missing = _unprinted(row, book)
        reference = book.get(row.ref)
        kind = _kind(row)
        name = _outlook_name(row, kind, reference.text if reference else "")
        end = row.value if row.range_end is None else row.range_end
        if "tax" in row.measure.lower():
            continue
        if any(
            o.item.period == _period(row) and o.item.measure == name for o in result
        ):
            continue
        if missing or row.value > end:
            notes.append(f"letter: dropped outlook '{row.measure}' ({missing})")
            continue
        if _quarter_unnamed(row, book):
            notes.append(f"letter: dropped outlook '{row.measure}' (no quarter)")
            continue
        size = 1.0 if row.unit == "percent" else SCALE[row.scale]
        low, high = row.value * size, end * size
        if row.plus_minus and row.plus_minus_unit == "basis_points":
            low, high = low - row.plus_minus / 100, high + row.plus_minus / 100
        elif row.plus_minus:
            low *= 1 - row.plus_minus / 100
            high *= 1 + row.plus_minus / 100
        result.append(
            Outlook(
                item=OutlookItem(
                    measure=name,
                    period=_period(row),
                    low=low,
                    high=high,
                    unit="USD_per_share" if kind == "eps" else row.unit,
                    refs=[row.ref],
                ),
                kind=kind,
                quarter=row.quarter,
                fiscal_year=row.fiscal_year,
                adjusted=row.adjusted,
                extra_week=bool(
                    reference and _EXTRA_WEEK.search(reference.text.lower())
                ),
            )
        )
    return result


def _once(outlook: list[Outlook]) -> list[Outlook]:
    """An adjusted forecast equal to the reported one says nothing new."""
    reported = {
        (o.kind, o.item.period, o.item.low, o.item.high)
        for o in outlook
        if not o.adjusted
    }
    return [
        o
        for o in outlook
        if not (
            o.adjusted and (o.kind, o.item.period, o.item.low, o.item.high) in reported
        )
    ]


def _period(row: OutlookDraft) -> str:
    year = f"FY{row.fiscal_year}"
    return f"Q{row.quarter} {year}" if row.quarter else year


def _kind(row: OutlookDraft) -> str:
    words = _KIND_WORDS.get(row.kind)
    in_percent = row.kind in ("gross_margin", "operating_margin")
    if words is None or not words.search(row.measure.replace("_", " ")):
        return "other"
    return row.kind if in_percent == (row.unit == "percent") else "other"


def _outlook_name(row: OutlookDraft, kind: str, passage: str) -> str:
    name = _KINDS.get(kind, row.measure.replace("_", " "))
    if name.lower() == "operating margin" and re.search(
        r"ebitda margin", passage, re.I
    ):
        return "Adjusted EBITDA margin"
    if kind not in _KINDS and (printed := re.search(re.escape(name), passage, re.I)):
        name = printed[0]
    name = name[:1].upper() + name[1:]
    return f"{name} (adjusted)" if row.adjusted and kind in _KINDS else name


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
        found = measure_named(measures, outlook.item.measure)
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


def measure_named(measures: list[Measure], name: str) -> Measure | None:
    """The reported measure a forecast names: "Take rate" for "take_rate"."""
    wanted = _key(name.replace("_", " "))
    return next(
        (
            m
            for m in measures
            if m.value is not None
            and (wanted <= _key(m.name) or _key(m.name) <= wanted)
        ),
        None,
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
            parts.append(measured(m.value, m.unit, m.counted))
        if m.change is not None:
            parts.append(f"{m.change:+g}%")
        if m.prior_change is not None:
            parts.append(f"after {m.prior_change:+g}% the quarter before")
        elif m.change is None and m.value is not None and m.prior_value is not None:
            parts.append(f"{measured(m.prior_value, m.unit)} the quarter before")
        if parts:
            text = f"{m.name}: {', '.join(parts)}."
            if _TAKE_RATE.search(m.name):
                text += (
                    " A take rate is revenue divided by the value of what buyers "
                    "spend on the platform, so it counts ads, payments, and services "
                    "as well as fees; it is not a commission rate."
                )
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


def measured(value: float, unit: str, counted: str | None = None) -> str:
    if unit == "percent":
        return f"{value:g}%"
    # A selling price of $2.31 loses its point in whole dollars.
    text = per_share(value) if abs(value) < 1000 else money(value)
    if unit == "USD":
        return text
    text = text.replace("$", "").removesuffix(".00")
    return f"{text} {counted}" if counted else text
