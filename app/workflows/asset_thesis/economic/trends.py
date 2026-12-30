"""Like-for-like comparisons on a company's history. No text, no model.

Growth always compares a period with the same period a year earlier, and only on
one accounting basis. Profit is read with and without one-off costs, because a
write-down or a layoff charge moves a margin without changing the business.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from app.domain.schemas.economic_data import FinancialHistory, PeriodFigure, Span
from app.workflows.asset_thesis.economic.special_costs import SpecialCost

_YEAR = timedelta(days=364)


@dataclass(frozen=True)
class Compared:
    """One value against the same period a year earlier."""

    now: PeriodFigure
    before: PeriodFigure

    @property
    def growth(self) -> float | None:
        if self.before.value <= 0:
            return None
        return self.now.value / self.before.value - 1

    @property
    def extra_days(self) -> int:
        """A 14-week quarter against 13 weeks flatters growth."""
        return self.now.days - self.before.days


@dataclass(frozen=True)
class Margin:
    period: PeriodFigure
    profit: float
    revenue: float
    one_off: float
    evidence_ids: list[str]

    @property
    def reported(self) -> float:
        return self.profit / self.revenue

    @property
    def without_one_offs(self) -> float:
        return (self.profit + self.one_off) / self.revenue


class Trends:
    def __init__(
        self, history: FinancialHistory, stated_costs: Iterable[SpecialCost] = ()
    ) -> None:
        self.history = history
        self.stated_costs = list(stated_costs)
        self.profit = history.profit_measure
        self.latest = history.latest_quarter_end
        self.year_end = history.year_ends[0] if history.year_ends else None

    def compared(self, metric: str, span: Span, end: date | None) -> Compared | None:
        now = self.history.get(metric, span, end)
        if now is None:
            return None
        before = self.history.get(metric, span, now.end - _YEAR)
        if before is None or before.old_basis != now.old_basis:
            return None
        return Compared(now, before)

    def quarterly_growth(self, metric: str, count: int) -> list[Compared]:
        """Newest first, stopping where the basis changes."""
        result: list[Compared] = []
        for figure in self.history.series(metric, "quarter")[:count]:
            pair = self.compared(metric, "quarter", figure.end)
            if pair is None or pair.growth is None:
                break
            result.append(pair)
        return result

    def margin(self, span: Span, end: date | None) -> Margin | None:
        revenue = self.history.get("revenue", span, end)
        profit = self.history.get(self.profit, span, end)
        if revenue is None or profit is None or revenue.value <= 0:
            return None
        one_off, ids = self.one_off_costs(span, end)
        return Margin(
            period=revenue,
            profit=profit.value,
            revenue=revenue.value,
            one_off=one_off,
            evidence_ids=[*profit.evidence_ids, *revenue.evidence_ids, *ids],
        )

    def one_off_costs(self, span: Span, end: date | None) -> tuple[float, list[str]]:
        """Restructuring, write-downs, and legal provisions inside the profit.

        Tags overlap: restructuring may already contain the write-down. The
        combined tag is used when present, otherwise the largest single one, so
        the result can be too low but never counts a cost twice. For the same
        reason the costs the results letter names replace the tagged ones only
        when they add up to more.
        """
        get = self.history.get
        combined = get("restructuring_and_impairment", span, end)
        parts = (
            [combined]
            if combined
            else [
                get(metric, span, end)
                for metric in (
                    "restructuring",
                    "goodwill_impairment",
                    "asset_impairment",
                )
            ]
        )
        largest = max((p for p in parts if p), key=lambda p: p.value, default=None)
        found = [
            p for p in (largest, get("litigation", span, end)) if p and p.value > 0
        ]
        tagged = sum(p.value for p in found)
        stated = [] if span == "year" else self._stated(end)
        if (total := sum(c.amount for c in stated)) > tagged:
            return total, [c.evidence.evidence_id for c in stated]
        return tagged, [e for p in found for e in p.evidence_ids]

    def _stated(self, end: date | None) -> list[SpecialCost]:
        return [c for c in self.stated_costs if c.end == (end or self.latest)]

    @property
    def recent_span(self) -> Span:
        """The year to date once a quarter is out, the full year before that."""
        ytd = self.history.series("revenue", "year_to_date")
        return "year_to_date" if len(ytd) == 2 else "year"

    @property
    def recent_end(self) -> date | None:
        return self.latest if self.recent_span == "year_to_date" else self.year_end
