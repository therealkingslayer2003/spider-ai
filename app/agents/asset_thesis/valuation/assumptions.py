"""Base DCF assumptions derived in code from three fiscal years of facts.

Policy: revenue growth starts at the two-year CAGR (clamped) and fades linearly
toward terminal growth; margin, D&A and capex ratios are three-year averages;
the tax rate is the average effective rate; the working-capital ratio is the
average change in operating working capital over revenue. A missing input
falls back to an explicit, recorded assumption, never a silent zero.
"""

from dataclasses import dataclass, field
from datetime import date
from statistics import mean

from app.agents.asset_thesis.valuation.policy import ValuationPolicy
from app.domain.schemas.asset_thesis import DcfAssumptions, DcfForecastAssumptions
from app.domain.schemas.thesis_data import PreparedFinancials

_TAX_CAP = 0.35
_WC_CLAMP = 0.05


@dataclass
class BaseAssumptions:
    values: DcfAssumptions | None
    unavailable_reason: str | None
    revenue_base: float | None
    base_period_end: date | None
    historical_growth: float | None
    notes: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)


def derive_base_assumptions(
    financials: PreparedFinancials | None, policy: ValuationPolicy
) -> BaseAssumptions:
    if financials is None or len(financials.fiscal_year_ends) < 3:
        return BaseAssumptions(
            None, "Three complete fiscal years are needed.", None, None, None
        )
    ends = financials.fiscal_year_ends[:3]
    annual = {(i.metric, i.period_end): i for i in financials.annual}
    used: list[str] = []

    def value(metric: str, end: date) -> float | None:
        item = annual.get((metric, end))
        if item is None or item.value is None:
            return None
        used.extend(e for e in item.evidence_ids if e not in used)
        return item.value

    revenue = [value("revenue", end) for end in ends]
    if any(r is None or r <= 0 for r in revenue):
        return BaseAssumptions(
            None, "Positive revenue for three fiscal years is needed.", None, None, None
        )
    notes: list[str] = []
    historical = (revenue[0] / revenue[2]) ** 0.5 - 1
    growth = min(max(historical, policy.growth_floor), policy.growth_cap)
    if growth != historical:
        notes.append(
            f"Base revenue growth was clamped from {historical:.1%} to {growth:.1%} "
            "by policy."
        )

    margins = _ratios(value, "operating_income", ends, revenue)
    if not margins:
        return BaseAssumptions(
            None, "Operating income is unavailable.", None, None, historical
        )
    margin = mean(margins)

    tax_rates = [
        tax / pretax
        for end in ends
        if (tax := value("income_tax_expense", end)) is not None
        and (pretax := value("income_before_tax", end))
        and pretax > 0
    ]
    if tax_rates:
        tax = min(max(mean(tax_rates), 0.0), _TAX_CAP)
    else:
        tax = policy.fallback_tax_rate
        notes.append(
            f"The effective tax rate is unavailable; the policy rate {tax:.0%} is used."
        )

    da = _ratios(value, "depreciation_and_amortization", ends, revenue)
    if not da:
        notes.append("D&A is unavailable; no D&A add-back is assumed.")
    capex = _ratios(value, "capital_expenditures", ends, revenue)
    if not capex:
        return BaseAssumptions(
            None, "Capital expenditures are unavailable.", None, None, historical
        )
    working_capital = _working_capital_ratio(financials, ends, revenue, used, notes)
    if working_capital is None:
        working_capital = 0.0
        notes.append(
            "Working-capital history is incomplete; no working-capital change is "
            "assumed."
        )

    years = [
        DcfForecastAssumptions(
            year=year,
            revenue_growth=growth
            + (policy.terminal_growth_rate - growth) * (year - 1) / 5,
            operating_margin=margin,
            tax_rate=tax,
            depreciation_and_amortization_to_revenue=mean(da) if da else 0.0,
            capital_expenditures_to_revenue=mean(capex),
            change_in_working_capital_to_revenue=working_capital,
        )
        for year in range(1, 6)
    ]
    return BaseAssumptions(
        values=DcfAssumptions(
            discount_rate=policy.discount_rate,
            terminal_growth_rate=policy.terminal_growth_rate,
            forecast_years=years,
        ),
        unavailable_reason=None,
        revenue_base=revenue[0],
        base_period_end=ends[0],
        historical_growth=historical,
        notes=notes,
        evidence_ids=used,
    )


def _ratios(value, metric, ends, revenue) -> list[float]:
    return [
        amount / rev
        for end, rev in zip(ends, revenue, strict=True)
        if (amount := value(metric, end)) is not None
    ]


def _working_capital_ratio(financials, ends, revenue, used, notes) -> float | None:
    sheet = {(i.metric, i.period_end): i for i in financials.balance_sheet}

    def nwc(end: date) -> float | None:
        items = [
            sheet.get((m, end))
            for m in (
                "current_assets",
                "cash_and_cash_equivalents",
                "current_liabilities",
            )
        ]
        if any(i is None or i.value is None for i in items):
            return None
        for item in items:
            used.extend(e for e in item.evidence_ids if e not in used)
        assets, cash, liabilities = (i.value for i in items)
        return assets - cash - liabilities

    levels = [nwc(end) for end in ends]
    changes = [
        (levels[i] - levels[i + 1]) / revenue[i]
        for i in range(len(ends) - 1)
        if levels[i] is not None and levels[i + 1] is not None
    ]
    if not changes:
        return None
    ratio = mean(changes)
    clamped = min(max(ratio, -_WC_CLAMP), _WC_CLAMP)
    if clamped != ratio:
        notes.append(
            f"The working-capital ratio was clamped from {ratio:.1%} to {clamped:.1%} "
            "by policy."
        )
    return clamped
