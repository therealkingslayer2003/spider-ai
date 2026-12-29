"""Read revenue and profit by business line from a filing's inline XBRL.

The Company Facts API leaves out every figure reported per segment or product,
but the filing's own HTML tags them. One axis is chosen per filing: the one whose
lines add up to total revenue, preferring products and services over legal
segments. Subtotals such as "Total Intel Products" are recognised because they
equal the sum of other lines, and are left out.
"""

import re
import warnings
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from itertools import combinations

from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

from app.domain.schemas.economic_data import BusinessLine, LineFigure

_REVENUE = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
)
_PROFIT = ("OperatingIncomeLoss", "NetIncomeLoss", "ProfitLoss")
_AXES = ("ProductOrServiceAxis", "StatementBusinessSegmentsAxis")
_CONSOLIDATION = "ConsolidationItemsAxis"
_GEOGRAPHY = "StatementGeographicalAxis"
_ELIMINATION = "IntersegmentEliminationMember"
_OPERATING = "OperatingSegmentsMember"
_TOTAL = re.compile(r"ReportableSegment|Aggregation|^Total|OperatingSegmentsMember")
_WORDS = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\b|\d)|[A-Z]?[a-z]+|\d+")
_MAX_LINES = 12
_MATCH = 0.001


@dataclass(frozen=True)
class _Tagged:
    concept: str
    axes: dict[str, str]
    start: date
    end: date
    value: float


def read_business_lines(html: bytes) -> tuple[list[BusinessLine], str | None]:
    """Lines of the latest periods in one 10-K or 10-Q, and the profit concept."""
    tagged = _tagged_facts(html)
    periods = {(t.start, t.end) for t in tagged}
    if not periods:
        return [], None
    latest = max(end for _, end in periods)
    total = {
        (t.start, t.end): t.value
        for concept in reversed(_REVENUE)
        for t in tagged
        if t.concept == concept and not t.axes
    }
    newest = [(p, v) for p, v in total.items() if p[1] == latest]
    if not newest:
        return [], None
    # The longest period ending last: the year in a 10-K, the year to date else.
    period, amount = min(newest, key=lambda item: item[0][0])

    best: tuple[int, list[str], str, str] | None = None
    for axis in _AXES:
        for concept in _REVENUE:
            values = _by_member(tagged, axis, concept, period)
            if axis == "StatementBusinessSegmentsAxis":
                values = _without_subtotals(values)
            main = _main_lines(
                values, amount, _eliminated(tagged, axis, concept, period)
            )
            if len(main) > 1 and (best is None or len(main) > best[0]):
                best = (len(main), main, axis, concept)
                break
    if best is None:
        return [], None
    _, main, axis, revenue_concept = best
    parts = set(_by_member(tagged, axis, revenue_concept, period))
    if axis == "StatementBusinessSegmentsAxis":
        parts = set(
            _without_subtotals(_by_member(tagged, axis, revenue_concept, period))
        )
    profit_concept = next(
        (
            c
            for c in _PROFIT
            if len(set(_by_member(tagged, axis, c, period)) & set(main)) > 1
        ),
        None,
    )
    figures: dict[str, list[LineFigure]] = {}
    for start, end in sorted(periods, reverse=True):
        for metric, concept in (
            ("revenue", revenue_concept),
            ("profit", profit_concept),
        ):
            if concept is None:
                continue
            for member, value in _by_member(
                tagged, axis, concept, (start, end)
            ).items():
                figures.setdefault(member, []).append(
                    LineFigure(metric=metric, start=start, end=end, value=value)
                )
    lines = [
        BusinessLine(
            key=member, name=line_name(member), main=member in main, figures=rows
        )
        for member, rows in figures.items()
        if member in parts and not _TOTAL.search(member)
    ]
    lines.sort(key=lambda line: (not line.main, -_latest(line, period)))
    return lines[:_MAX_LINES], profit_concept


def line_name(member: str) -> str:
    """ "ValueAddedServicesAndSolutionsMember" as "Value Added Services and Solutions"."""  # noqa: E501
    words = _WORDS.findall(re.sub(r"(Segment)?Member$", "", member)) or [member]
    return " ".join(w.lower() if w in ("And", "Of", "The") else w for w in words)


def _latest(line: BusinessLine, period: tuple[date, date]) -> float:
    return next(
        (
            f.value
            for f in line.figures
            if f.metric == "revenue" and (f.start, f.end) == period
        ),
        0.0,
    )


def _tagged_facts(html: bytes) -> list[_Tagged]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        soup = BeautifulSoup(html, "html.parser")
    contexts: dict[str, tuple[dict[str, str], date, date]] = {}
    for context in soup.find_all("xbrli:context"):
        start, end = context.find("xbrli:startdate"), context.find("xbrli:enddate")
        if start is None or end is None:
            continue
        axes = {
            _local(str(m.get("dimension", ""))): _local(m.get_text(strip=True))
            for m in context.find_all("xbrldi:explicitmember")
        }
        contexts[str(context.get("id"))] = (
            axes,
            date.fromisoformat(start.get_text(strip=True)),
            date.fromisoformat(end.get_text(strip=True)),
        )
    wanted = {*_REVENUE, *_PROFIT}
    result = []
    for fact in soup.find_all("ix:nonfraction"):
        concept = _local(str(fact.get("name", "")))
        context = contexts.get(str(fact.get("contextref")))
        value = _value(fact) if concept in wanted and context else None
        if value is not None and context is not None:
            result.append(_Tagged(concept, *context, value))
    return result


def _local(name: str) -> str:
    return name.rsplit(":", 1)[-1]


def _value(fact: Tag) -> float | None:
    text = fact.get_text(strip=True).replace(",", "")
    if fact.get("format") and "zero" in str(fact["format"]):
        text = "0"
    try:
        number = float(text)
    except ValueError:
        return None
    scaled = number * 10 ** int(str(fact.get("scale") or 0))
    return -scaled if fact.get("sign") == "-" else scaled


def _by_member(
    tagged: Iterable[_Tagged], axis: str, concept: str, period: tuple[date, date]
) -> dict[str, float]:
    """Value per line; a line split only by geography is added up."""
    direct: dict[str, float] = {}
    split: dict[str, dict[str, float]] = {}
    for fact in tagged:
        if fact.concept != concept or (fact.start, fact.end) != period:
            continue
        member = fact.axes.get(axis)
        rest = {k: v for k, v in fact.axes.items() if k != axis}
        if member is None or rest.pop(_CONSOLIDATION, _OPERATING) != _OPERATING:
            continue
        # With and without the operating-segments tag, the first one shown counts.
        if not rest:
            direct.setdefault(member, fact.value)
        elif set(rest) == {_GEOGRAPHY}:
            split.setdefault(member, {}).setdefault(rest[_GEOGRAPHY], fact.value)
    for member, parts in split.items():
        if len(parts) > 1:
            direct.setdefault(member, sum(parts.values()))
    return direct


def _eliminated(tagged, axis: str, concept: str, period) -> float:
    return next(
        (
            t.value
            for t in tagged
            if t.concept == concept
            and (t.start, t.end) == period
            and t.axes == {_CONSOLIDATION: _ELIMINATION}
        ),
        0.0,
    )


def _without_subtotals(values: dict[str, float]) -> dict[str, float]:
    """Drop a segment that only adds up other segments."""
    names = [n for n in values if values[n]][:_MAX_LINES]
    return {
        name: value
        for name, value in values.items()
        if not any(
            abs(sum(values[n] for n in group) - value) <= _MATCH * abs(value)
            for size in range(2, len(names))
            for group in combinations([n for n in names if n != name], size)
        )
    }


def _main_lines(values: dict[str, float], total: float, eliminated: float) -> list[str]:
    """The smallest set of at least two lines that adds up to total revenue."""
    names = [n for n in values if not _TOTAL.search(n) and values[n]][:_MAX_LINES]
    # Without eliminations first: most companies report lines net of them.
    for target in dict.fromkeys((total, total - eliminated)):
        for size in range(2, len(names) + 1):
            for group in combinations(names, size):
                added = sum(values[n] for n in group)
                if abs(added - target) <= _MATCH * abs(total):
                    return list(group)
    return []
