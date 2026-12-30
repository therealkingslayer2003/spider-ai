"""The Company Facts block for T1: sourced figures plus code-computed ratios.

The model receives labels (F1, F2, ...) and never does arithmetic. Every growth
rate and margin it may quote is computed here, for every period, named by
fiscal year (FY2025 vs FY2024), and points back to the labels of its inputs.
Live runs showed a small model miscalculates ratios and misreads date-only
period names.
"""

from dataclasses import dataclass, field
from datetime import date

from app.domain.schemas.asset_thesis import CompanyFactEvidence, ThesisFinancialInput
from app.domain.schemas.thesis_data import PreparedFinancials

_ANNUAL_METRICS = (
    "revenue",
    "operating_income",
    "net_income",
    "net_cash_from_operating_activities",
    "capital_expenditures",
)
_QUARTERLY_METRICS = ("revenue", "operating_income", "net_income")
_GROWTH_METRICS = ("revenue", "operating_income", "net_income")
# Net and operating income growth further apart than this: a gain or loss on a sale,
# an impairment, or tax drove net income, and its growth rate misleads.
_ONE_OFF_GAP = 0.5
_MARGINS = (("operating margin", "operating_income"), ("net margin", "net_income"))


@dataclass(frozen=True)
class FactsBlock:
    text: str
    facts: list[CompanyFactEvidence]
    computed_percentages: set[float] = field(default_factory=set)


def fiscal_year_name(end: date) -> str:
    return f"FY{end.year}"


def quarter_amounts(financials: PreparedFinancials | None) -> list[float]:
    """Reported three-month amounts, for the check that no one calls them a year's."""
    return [i.value for i in financials.quarterly if i.value] if financials else []


def outside_operations(net_income_growth: float, operating_growth: float) -> bool:
    """Net income moved so unlike operating income that one-off items drove it."""
    return abs(net_income_growth - operating_growth) > _ONE_OFF_GAP


def build_facts_block(financials: PreparedFinancials | None) -> FactsBlock:
    if financials is None:
        return FactsBlock("(SEC Company Facts are unavailable.)", [])
    records = {record.evidence_id: record for record in financials.evidence}
    facts: list[CompanyFactEvidence] = []
    labels: dict[str, str] = {}

    def label(item: ThesisFinancialInput) -> str | None:
        if item.value is None or not item.evidence_ids:
            return None
        names = []
        for evidence_id in item.evidence_ids:
            if evidence_id not in labels:
                labels[evidence_id] = f"F{len(labels) + 1}"
                facts.append(records[evidence_id])
            names.append(labels[evidence_id])
        return "+".join(names)

    lines: list[str] = []
    annual = {(i.metric, i.period_end): i for i in financials.annual}
    for end in financials.fiscal_year_ends:
        period = f"{fiscal_year_name(end)} (ended {end})"
        for metric in _ANNUAL_METRICS:
            item = annual.get((metric, end))
            if item is None:
                continue
            tag = label(item)
            if tag is None:
                lines.append(f"- {metric}, {period}: unavailable")
            else:
                lines.append(f"- [{tag}] {metric}, {period}: {item.value:,.0f}")
    quarter_ends = sorted({i.period_end for i in financials.quarterly}, reverse=True)
    quarterly = {(i.metric, i.period_end): i for i in financials.quarterly}
    for end in quarter_ends:
        for metric in _QUARTERLY_METRICS:
            item = quarterly.get((metric, end))
            if item is None:
                continue
            tag = label(item)
            if tag is not None:
                lines.append(
                    f"- [{tag}] {metric}, three months ended {end}: {item.value:,.0f}"
                )

    computed = _Computed(labels)
    ends = financials.fiscal_year_ends
    for newer, older in zip(ends, ends[1:], strict=False):
        names = (fiscal_year_name(newer), fiscal_year_name(older))
        for metric in _GROWTH_METRICS:
            computed.growth(annual, metric, newer, older, f"{names[0]} vs {names[1]}")
    for end in ends:
        computed.margins(annual, end, fiscal_year_name(end))
    if len(quarter_ends) == 2:
        newer, older = quarter_ends
        for metric in _GROWTH_METRICS:
            computed.growth(
                quarterly,
                metric,
                newer,
                older,
                f"quarter ended {newer} vs quarter ended {older}",
            )
    for end in quarter_ends:
        computed.margins(quarterly, end, f"quarter ended {end}")
    for newer, older in zip(ends, ends[1:], strict=False):
        computed.margin_changes(
            annual, newer, older, fiscal_year_name(newer), fiscal_year_name(older)
        )
    if len(quarter_ends) == 2:
        newer, older = quarter_ends
        computed.margin_changes(
            quarterly, newer, older, f"quarter ended {newer}", f"quarter ended {older}"
        )

    text = "\n".join(lines) or "(no Company Facts values)"
    if computed.lines:
        text += (
            "\nComputed by code (quote these exactly, with their period names, and "
            "cite the input labels):\n" + "\n".join(computed.lines)
        )
    return FactsBlock(text, facts, computed.values)


class _Computed:
    def __init__(self, labels: dict[str, str]) -> None:
        self._labels = labels
        self.lines: list[str] = []
        self.values: set[float] = set()

    def growth(self, table, metric, newer, older, period: str) -> None:
        a, b = table.get((metric, newer)), table.get((metric, older))
        ta, tb = self._tags(a), self._tags(b)
        if not (ta and tb) or b.value <= 0:
            # Growth from a zero or negative base is not meaningful.
            return
        if a.value < 0:
            # "-1210%" is arithmetic, not information.
            self.lines.append(
                f"- {metric}, {period}: turned from a profit to a loss "
                f"(from {ta}, {tb})"
            )
            return
        rate = a.value / b.value - 1
        if metric == "net_income":
            now, before = (
                table.get(("operating_income", end)) for end in (newer, older)
            )
            if now and before and now.value is not None and (before.value or 0) > 0:
                operating = now.value / before.value - 1
                if outside_operations(rate, operating):
                    self.lines.append(
                        f"- net_income, {period}: no growth rate, because items "
                        "outside operations (a sale, an impairment, or tax) drove "
                        f"the change (from {ta}, {tb})"
                    )
                    return
        self._add(f"{metric} growth, {period}", rate, ta, tb)

    def margins(self, table, end, period: str) -> None:
        revenue = table.get(("revenue", end))
        tr = self._tags(revenue)
        if not tr or not revenue.value:
            return
        for name, metric in _MARGINS:
            income = table.get((metric, end))
            ti = self._tags(income)
            if ti:
                self._add(f"{name}, {period}", income.value / revenue.value, ti, tr)

    def margin_changes(self, table, newer, older, name: str, prior: str) -> None:
        """A margin moves in percentage points; a model calls that a percentage."""
        for label, metric in _MARGINS:
            items = [
                table.get((m, end))
                for end in (newer, older)
                for m in (metric, "revenue")
            ]
            tags = [self._tags(item) for item in items]
            if not all(tags) or not (items[1].value and items[3].value):
                continue
            new, old = (
                round(items[i].value / items[i + 1].value * 100, 1) for i in (0, 2)
            )
            # From the rounded margins, so the three printed numbers agree.
            change = new - old
            self.values.add(round(change, 1))
            self.lines.append(
                f"- {label} change, {name} vs {prior}: {change:+.1f} "
                f"percentage points (from {', '.join(tags)})"
            )

    def _add(self, name: str, ratio: float, *tags: str) -> None:
        self.values.add(round(ratio * 100, 1))
        self.lines.append(f"- {name}: {ratio:.1%} (from {', '.join(tags)})")

    def _tags(self, item: ThesisFinancialInput | None) -> str | None:
        if item is None or item.value is None:
            return None
        names = [self._labels[e] for e in item.evidence_ids if e in self._labels]
        return "+".join(names) or None
