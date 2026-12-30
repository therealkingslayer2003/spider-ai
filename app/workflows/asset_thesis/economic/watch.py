"""The menu of things to watch: code sets every level and threshold, the model picks.

A small model names good topics but invents their thresholds, and two outcomes it
writes in words often leave a gap or overlap. So code prepares each candidate with
where it is now and the bars a result can be judged against: the level that keeps
the current trend, the same quarter a year ago, or management's own forecast. An
open question picks one bar and a side; "at or above" and "below" leave no gap.
A year-ago figure from before a business was sold is shown but never offered as a
bar, because it is not like for like.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from app.workflows.asset_thesis.economic.letter import (
    LetterFigures,
    Outlook,
    amount,
    amount_range,
    measure_named,
    measured,
)
from app.workflows.asset_thesis.economic.sheet import LinePoint, SheetBuilder
from app.workflows.asset_thesis.economic.words import (
    money,
    moved,
    quarter_name,
    rate,
    share,
)

_QUARTER = range(80, 101)
# A forecast this far from the last quarter is a turn, not rounding.
_GAP = 0.01
# A rate such as a take rate moves in tenths of a point.
_POINTS = 0.3
_MIN_SHARE = 0.15
# A 14-week quarter has one-thirteenth more selling time than a 13-week one.
_WEEK_SHARE = 13 / 14


@dataclass(frozen=True)
class Bar:
    """A threshold a result is judged against, written by code.

    ``outside`` says the bar lies above or below management's own forecast, so a
    reading that the result clears it bets against management.
    """

    id: str
    text: str
    outside: Literal["above", "below"] | None = None


@dataclass(frozen=True)
class WatchCandidate:
    id: str
    measure: str
    level: str
    refs: tuple[str, ...]
    bars: tuple[Bar, ...] = ()


@dataclass(frozen=True)
class NextReport:
    period: str
    end: date
    when: str
    where: str

    @property
    def year_ago(self) -> str:
        """ "Q4 FY2026" is compared with "Q4 FY2025"."""
        head, year = self.period.rsplit("FY", 1)
        return f"{head}FY{int(year) - 1}"


def next_report(sheet: SheetBuilder, results_date: date | None) -> NextReport | None:
    trends = sheet.trends
    if trends.latest is None or trends.year_end is None:
        return None
    end = trends.latest + timedelta(days=91)
    period = quarter_name(end, trends.year_end)
    form = "10-K" if period.startswith("Q4") else "10-Q"
    when = f"With the {period} results"
    when += (
        f", expected around {results_date:%b %-d, %Y} (Yahoo Finance calendar)"
        if results_date
        else "; the date is not announced yet"
    )
    return NextReport(
        period=period,
        end=end,
        when=f"{when}.",
        where=f"The results letter (8-K, item 2.02), then the {form}.",
    )


def forecast_conflicts(
    sheet: SheetBuilder, letter: LetterFigures, report: NextReport
) -> list[str]:
    """Where management expects less, or more, than the last quarter delivered."""
    rows = []
    trends = sheet.trends
    latest = trends.compared("revenue", "quarter", trends.latest)
    growth = _implied_growth(sheet, letter, report)
    expected = _forecast(letter, report)
    year_ago = trends.history.get(
        "revenue", "quarter", report.end - timedelta(days=364)
    )
    if growth and expected and year_ago and latest and latest.growth is not None:
        low = expected.item.low / year_ago.value - 1
        high = expected.item.high / year_ago.value - 1
        if high < latest.growth - _GAP or low > latest.growth + _GAP:
            word = "slower" if high < latest.growth else "faster"
            rows.append(
                f"Management's revenue forecast for {report.period} means growth of "
                f"{growth}, {word} than the {rate(latest.growth)} of the last quarter."
            )
    gross = trends.history.get("gross_profit", "quarter", trends.latest)
    margin = next(
        (
            o.item
            for o in letter.outlook
            if o.kind == "gross_margin"
            and not o.adjusted
            and o.item.period == report.period
        ),
        None,
    )
    if gross and latest and margin:
        now = gross.value / latest.now.value
        if margin.high / 100 < now - _GAP or margin.low / 100 > now + _GAP:
            word = "below" if margin.high / 100 < now else "above"
            rows.append(
                f"Management expects a gross margin of {amount_range(margin)} in "
                f"{report.period}, {word} the {share(now)} of the last quarter."
            )
    for outlook in letter.outlook:
        item = outlook.item
        if outlook.kind != "other" or item.unit != "percent":
            continue
        found = measure_named(letter.measures, item.measure)
        if item.period != report.period or found is None or found.unit != "percent":
            continue
        last = found.value or 0.0
        if item.high < last - _POINTS or item.low > last + _POINTS:
            word = "below" if item.high < last else "above"
            rows.append(
                f"Management expects {item.measure} of {amount_range(item)} in "
                f"{report.period}, {word} the {last:g}% of the last quarter."
            )
    return rows


def watch_candidates(
    sheet: SheetBuilder, letter: LetterFigures, report: NextReport
) -> list[WatchCandidate]:
    found: list[tuple[str, str, tuple[str, ...], list]] = []
    found += _revenue(sheet, letter, report)
    found += _lines(sheet, letter, report)
    found += _margin(sheet, report)
    found += _other_outlook(letter, report)
    found += _measures(letter, report)
    found += _cash(sheet, report)
    candidates = []
    for measure, level, refs, bars in found:
        if not bars:
            continue
        number = len(candidates) + 1
        candidates.append(
            WatchCandidate(
                f"W{number}",
                measure,
                level,
                refs,
                tuple(
                    Bar(f"W{number}{chr(97 + i)}", *_bar(item))
                    for i, item in enumerate(bars)
                ),
            )
        )
    return candidates


def _bar(item: str | tuple[str, str | None]) -> tuple[str, str | None]:
    return (item, None) if isinstance(item, str) else item


def _outside(value: float, expected: Outlook | None, base: float = 1.0):
    """Where ``value`` lies against the forecast, both divided by ``base``."""
    if expected is None:
        return None
    if value > expected.item.high / base * (1 + _GAP):
        return "above"
    if value < expected.item.low / base * (1 - _GAP):
        return "below"
    return None


def _revenue(sheet, letter: LetterFigures, report: NextReport):
    trends = sheet.trends
    year_ago = trends.history.get(
        "revenue", "quarter", report.end - timedelta(days=364)
    )
    latest = trends.compared("revenue", "quarter", trends.latest)
    comparable = (
        year_ago is not None and latest is not None and not year_ago.old_basis
    ) or (year_ago is not None and latest is not None and latest.now.old_basis)
    expected = _forecast(letter, report)
    measure = f"Revenue in {report.period}"
    keep = (
        year_ago.value * (1 + latest.growth)
        if comparable and year_ago and latest and latest.growth is not None
        else None
    )
    keep_bar = (
        [
            (
                f"{money(keep)}, which keeps the last quarter's growth of "
                f"{rate(latest.growth)}",
                _outside(keep, expected),
            )
        ]
        if keep is not None and latest and latest.growth is not None
        else []
    )
    if expected is not None:
        low, high = expected.item.low, expected.item.high
        text = f"Management expects {amount_range(expected.item)}."
        if comparable and year_ago:
            text += (
                f" A year earlier it was {money(year_ago.value)}, so that is growth "
                f"of {_growth_range(expected, year_ago.value)}"
            )
            if latest and latest.growth is not None:
                text += f", after {rate(latest.growth)} in the last quarter"
            text += "."
            if expected.extra_week:
                text += (
                    " The quarter has an extra week; without it the forecast means "
                    "growth of about "
                    f"{_growth_range(expected, year_ago.value, _WEEK_SHARE)}."
                )
        elif expected.extra_week:
            text += " The quarter has an extra week."
        bars = [f"{money(low)}, the low end of management's forecast"]
        if high > low:
            bars.append(f"{money(high)}, the top of management's forecast")
        return [(measure, text, tuple(expected.item.refs), bars + keep_bar)]
    if keep is None or year_ago is None or latest is None or latest.growth is None:
        return []
    return [
        (
            measure,
            f"{money(keep)} would keep growth at the last "
            f"quarter's {rate(latest.growth)}; a year earlier it was "
            f"{money(year_ago.value)}.",
            (),
            [*keep_bar, f"{money(year_ago.value)}, the level a year earlier"],
        )
    ]


def _forecast(letter: LetterFigures, report: NextReport) -> Outlook | None:
    return next(
        (
            o
            for o in letter.outlook
            if o.kind == "revenue" and o.item.period == report.period
        ),
        None,
    )


def _implied_growth(sheet, letter, report) -> str | None:
    """What management's revenue forecast means against the year-ago quarter."""
    expected = _forecast(letter, report)
    year_ago = sheet.trends.history.get(
        "revenue", "quarter", report.end - timedelta(days=364)
    )
    latest = sheet.trends.history.get("revenue", "quarter", sheet.trends.latest)
    if expected is None or year_ago is None or latest is None:
        return None
    if year_ago.old_basis != latest.old_basis:
        return None
    growth = _growth_range(expected, year_ago.value)
    if not expected.extra_week:
        return growth
    underlying = _growth_range(expected, year_ago.value, _WEEK_SHARE)
    return f"{growth}, or about {underlying} without its extra week"


def _growth_range(expected: Outlook, base: float, factor: float = 1.0) -> str:
    low = rate(expected.item.low * factor / base - 1)
    high = rate(expected.item.high * factor / base - 1)
    return low if low == high else f"{low} to {high}"


def _year_ago_line(sheet, point: LinePoint, report: NextReport) -> float | None:
    """The line's revenue in the coming quarter, one year back.

    For a fourth quarter that is the year's total minus nine months.
    """
    target = report.end - timedelta(days=364)
    for source in (sheet.lines, sheet.prior_lines):
        for line in source.lines if source else []:
            for f in line.figures:
                if (
                    line.key == point.line.key
                    and f.metric == "revenue"
                    and f.days in _QUARTER
                    and abs((f.end - target).days) < 8
                ):
                    return f.value
    if not report.period.startswith("Q4") or sheet.annual_lines is None:
        return None
    year = next(
        (
            f.value
            for line in sheet.annual_lines.lines
            if line.key == point.line.key
            for f in line.figures
            if f.metric == "revenue" and f.days > 340 and abs((f.end - target).days) < 8
        ),
        None,
    )
    nine = next(
        (
            f.value
            for f in point.line.figures
            if f.metric == "revenue"
            and 250 < f.days < 290
            and abs((f.end - (target - timedelta(days=91))).days) < 8
        ),
        None,
    )
    return year - nine if year is not None and nine is not None else None


def _lines(sheet, letter: LetterFigures, report: NextReport):
    points = [
        p
        for p in sheet.line_points(sheet.lines, _QUARTER)
        if p.line.main and p.growth is not None
    ]
    total = sum(p.now.value for p in points)
    old = sheet.trends.history.get(
        "revenue", "quarter", report.end - timedelta(days=364)
    )
    changed_basis = old is None or (
        old.old_basis
        and not any(
            f.old_basis for f in sheet.trends.history.series("revenue", "quarter")[:1]
        )
    )
    rows = []
    bases: dict[str, float] = {}
    for point in points:
        if total <= 0 or point.now.value < _MIN_SHARE * total:
            continue
        growth = point.growth or 0
        prior = sheet.prior_growth(point)
        text = f"It {moved(growth)} in the last quarter"
        base = None if changed_basis else _year_ago_line(sheet, point, report)
        bars: list[str | tuple[str, str | None]] = [
            (
                f"growth of {rate(growth)}, the last quarter's pace",
                _line_outside(sheet, letter, report, point, total, growth),
            )
        ]
        if prior is not None:
            text += f", after {rate(prior.growth or 0)} the quarter before"
            bars.append(
                f"growth of {rate(prior.growth or 0)}, the pace the quarter before"
            )
        if growth > 0:
            bars.append("growth of +0.0%, no growth")
        implied = _implied_growth(sheet, letter, report)
        if base and base > 0:
            bases[point.line.key] = base
            text += (
                f". It was {money(base)} in {report.year_ago}. For the whole company, "
                f"management's forecast means growth of {implied}"
                if implied
                else f". Keeping that pace takes {money(base * (1 + growth))} in "
                f"{report.period}, against {money(base)} a year earlier"
            )
        name = re.sub(r"\s+revenues?$", "", point.line.name, flags=re.IGNORECASE)
        rows.append(
            (
                f"{name} revenue growth in {report.period}, year over year",
                f"{text}.",
                (),
                bars,
            )
        )
    for point in points:
        profits = [f for f in point.line.figures if f.metric == "profit"]
        now = next(
            (f for f in profits if f.end == point.now.end and f.days in _QUARTER), None
        )
        before = next(
            (
                f
                for f in profits
                if now and f.days in _QUARTER and abs((now.end - f.end).days - 364) < 8
            ),
            None,
        )
        if now and before and (now.value < 0 or point.now.value >= _MIN_SHARE * total):
            word = "lost" if now.value < 0 else "earned"
            bars = [f"{money(now.value)}, the last quarter's result"]
            if now.value < 0:
                bars.append("$0, break-even")
            rows.append(
                (
                    f"{point.line.name} profit in {report.period}",
                    f"It {word} {money(abs(now.value))} in the last quarter; a year "
                    f"earlier the result was {money(before.value)}.",
                    (),
                    bars,
                )
            )
    rows += _balance(sheet, points, bases, report)
    return rows


def _line_outside(sheet, letter, report, point: LinePoint, total: float, growth):
    """A line that is most of the company cannot outgrow the company's forecast."""
    year_ago = sheet.trends.history.get(
        "revenue", "quarter", report.end - timedelta(days=364)
    )
    if point.now.value < 0.5 * total or year_ago is None or year_ago.value <= 0:
        return None
    return _outside(1 + growth, _forecast(letter, report), year_ago.value)


def _balance(sheet, points: list[LinePoint], bases: dict[str, float], report):
    """If the slower line keeps its pace, how fast the other one must grow."""
    latest = sheet.trends.compared("revenue", "quarter", sheet.trends.latest)
    pair = [p for p in points if p.line.key in bases]
    if len(pair) != 2 or len(points) != 2 or latest is None or latest.growth is None:
        return []
    slow, fast = sorted(pair, key=lambda p: p.growth or 0)
    a, b = bases[slow.line.key], bases[fast.line.key]
    target = latest.growth
    needed = ((a + b) * (1 + target) - a * (1 + (slow.growth or 0))) / b - 1
    return [
        (
            f"{fast.line.name} growth in {report.period}, against {slow.line.name}",
            f"If {slow.line.name} keeps growing {rate(slow.growth or 0)}, "
            f"{fast.line.name} must grow about {rate(needed)} for total growth to stay "
            f"at {rate(target)}; it grew {rate(fast.growth or 0)} in the last quarter.",
            (),
            [
                f"growth of {rate(needed)} for {fast.line.name}, which keeps total "
                f"growth at {rate(target)}"
            ],
        )
    ]


def _margin(sheet, report: NextReport):
    trends = sheet.trends
    now = trends.margin("quarter", trends.latest)
    if now is None or trends.latest is None:
        return []
    before = trends.margin("quarter", now.period.end - timedelta(days=364))
    ago = trends.margin("quarter", report.end - timedelta(days=364))
    text = f"{share(now.without_one_offs)} in the last quarter without special costs"
    if before and before.period.old_basis == now.period.old_basis:
        text += f", against {share(before.without_one_offs)} a year earlier"
    bars = [f"{share(now.without_one_offs)}, the last quarter's level"]
    if ago and ago.period.old_basis == now.period.old_basis:
        text += f"; in {report.year_ago} it was {share(ago.without_one_offs)}"
        bars.append(f"{share(ago.without_one_offs)}, the level in {report.year_ago}")
    return [
        (
            f"{sheet.profit_word.capitalize()} as a share of revenue, without special "
            f"costs, in {report.period}",
            f"{text}.",
            (),
            bars,
        )
    ]


def _other_outlook(letter: LetterFigures, report: NextReport):
    rows = []
    for outlook in letter.outlook:
        item = outlook.item
        if outlook.kind in ("revenue", "eps") or item.period != report.period:
            continue
        if outlook.adjusted and any(
            o.kind == outlook.kind and not o.adjusted and o.kind != "other"
            for o in letter.outlook
        ):
            continue
        text = f"Management expects {amount_range(item)}."
        bars = [f"{amount(item.low, item.unit)}, the low end of management's forecast"]
        if item.high > item.low:
            bars.append(
                f"{amount(item.high, item.unit)}, the top of management's forecast"
            )
        else:
            bars[0] = f"{amount(item.low, item.unit)}, management's forecast"
        found = measure_named(letter.measures, item.measure)
        if found is not None and found.unit == "percent" == item.unit:
            text += f" It was {found.value:g}% in the last quarter."
        rows.append(
            (f"{item.measure} in {report.period}", text, tuple(item.refs), bars)
        )
    return rows[:4]


def _measures(letter: LetterFigures, report: NextReport):
    rows = []
    for measure in letter.measures:
        if measure.change is not None:
            text = f"It changed {measure.change:+g}% in the last quarter"
            bars = [f"a change of {measure.change:+g}%, the last quarter's"]
            if measure.prior_change is not None:
                text += f", after {measure.prior_change:+g}% the quarter before"
        elif measure.value is not None and measure.prior_value is not None:
            now = measured(measure.value, measure.unit, measure.counted)
            before = measured(measure.prior_value, measure.unit)
            text = (
                f"It was {now} in the last quarter, after {before} the quarter before"
            )
            bars = [f"{now}, the last quarter's level"]
        else:
            continue
        rows.append(
            (f"{measure.name} in {report.period}", f"{text}.", measure.refs, bars)
        )
    return rows[:6]


def _cash(sheet, report: NextReport):
    """One quarter, like the next report; nine months say nothing about twelve."""
    history = sheet.trends.history
    texts, bars = [], []
    for end, label in (
        (sheet.trends.latest, "in the last quarter"),
        (report.end - timedelta(days=364), f"in {report.year_ago}"),
    ):
        flow = history.get("operating_cash_flow", "quarter", end)
        spent = history.get("capital_spending", "quarter", end)
        if flow is None or spent is None:
            continue
        value = money(flow.value - spent.value)
        texts.append(f"{value} {label}")
        if label.startswith("in the last") or not _sold_business(sheet):
            bars.append(f"{value}, the level {label.removeprefix('in ')}")
    if not texts:
        return []
    text = f"It was {' and '.join(texts)}."
    if len(texts) == 2 and _sold_business(sheet):
        text += (
            f" The {report.year_ago} figure still includes the business since sold, "
            "so it is not like for like."
        )
    return [(f"Cash left after capital spending in {report.period}", text, (), bars)]


def _sold_business(sheet) -> bool:
    """Cash flows are not restated when a business is sold; income is."""
    return sheet.sold_business
