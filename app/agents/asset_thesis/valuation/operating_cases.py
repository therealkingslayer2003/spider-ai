"""Low/high operating cases from the company's own reported history.

Policy: the low case starts revenue growth at the weakest year-over-year growth
and holds the operating margin at the lowest annual margin in the covered
fiscal years; the high case uses the strongest growth and the highest margin.
Growth fades to terminal growth exactly as in the base case and is clamped to
the policy floor/cap. With too little history the cases fall back to the policy
scenario deltas (base -/+ delta), and the valuation says so.
"""

from dataclasses import dataclass, field
from datetime import date

from app.agents.asset_thesis.valuation.policy import ValuationPolicy
from app.domain.schemas.asset_thesis import (
    DcfAssumptions,
    ScenarioId,
    ValuationAssumptionId,
)
from app.domain.schemas.thesis_data import PreparedFinancials

# Consecutive fiscal years are ~one year apart (52/53-week years included).
_YEAR_GAP_DAYS = range(350, 381)
OPERATING_ASSUMPTIONS: tuple[ValuationAssumptionId, ...] = (
    "revenue_growth",
    "operating_margin",
)
FIELDS: dict[ValuationAssumptionId, str] = {
    "revenue_growth": "revenue_growth",
    "operating_margin": "operating_margin",
    "tax_rate": "tax_rate",
    "depreciation_and_amortization_to_revenue": (
        "depreciation_and_amortization_to_revenue"
    ),
    "capital_expenditures_to_revenue": "capital_expenditures_to_revenue",
    "change_in_working_capital_to_revenue": "change_in_working_capital_to_revenue",
}
_NON_NEGATIVE = {
    "tax_rate",
    "depreciation_and_amortization_to_revenue",
    "capital_expenditures_to_revenue",
}

# assumption -> scenario -> yearly values (forecast years 1..5)
ScenarioPaths = dict[ValuationAssumptionId, dict[ScenarioId, list[float]]]


@dataclass(frozen=True)
class HistoricalOperatingRange:
    """Extremes of reported growth and margin over the covered fiscal years."""

    low_growth: float
    high_growth: float
    low_margin: float
    high_margin: float
    first_year: date
    last_year: date
    fiscal_years: int
    evidence_ids: list[str] = field(default_factory=list)


def historical_operating_range(
    financials: PreparedFinancials | None, policy: ValuationPolicy
) -> HistoricalOperatingRange | None:
    """None when fewer than ``policy.history_min_years`` usable years exist."""
    if financials is None:
        return None
    by_end: dict[date, dict[str, tuple[float, list[str]]]] = {}
    for item in financials.history:
        if item.value is not None:
            by_end.setdefault(item.period_end, {})[item.metric] = (
                item.value,
                item.evidence_ids,
            )
    # The newest unbroken run of years with positive revenue and operating income.
    years: list[date] = []
    for end in sorted(by_end, reverse=True):
        row = by_end[end]
        revenue = row.get("revenue")
        if revenue is None or revenue[0] <= 0 or "operating_income" not in row:
            break
        if years and (years[-1] - end).days not in _YEAR_GAP_DAYS:
            break
        years.append(end)
    if len(years) < policy.history_min_years:
        return None

    revenue = [by_end[end]["revenue"][0] for end in years]
    growths = [revenue[i] / revenue[i + 1] - 1 for i in range(len(years) - 1)]
    margins = [
        by_end[end]["operating_income"][0] / rev
        for end, rev in zip(years, revenue, strict=True)
    ]

    def clamp(value: float) -> float:
        return min(max(value, policy.growth_floor), policy.growth_cap)

    evidence = [
        evidence_id
        for end in years
        for metric in ("revenue", "operating_income")
        for evidence_id in by_end[end][metric][1]
    ]
    return HistoricalOperatingRange(
        low_growth=clamp(min(growths)),
        high_growth=clamp(max(growths)),
        low_margin=min(margins),
        high_margin=max(margins),
        first_year=years[-1],
        last_year=years[0],
        fiscal_years=len(years),
        evidence_ids=list(dict.fromkeys(evidence)),
    )


def scenario_paths(
    base: DcfAssumptions,
    policy: ValuationPolicy,
    history: HistoricalOperatingRange | None,
) -> ScenarioPaths:
    """Yearly low/base/high values for every scenario-capable assumption.

    Revenue growth and operating margin come from ``history`` when available;
    every other assumption (and the fallback) is base -/+ the policy delta.
    """
    paths: ScenarioPaths = {}
    for assumption, delta in policy.scenario_deltas.items():
        name = FIELDS[assumption]
        yearly = [getattr(year, name) for year in base.forecast_years]
        low = [v - delta for v in yearly]
        high = [v + delta for v in yearly]
        if assumption in _NON_NEGATIVE:
            low = [max(v, 0.0) for v in low]
        paths[assumption] = {"low": low, "base": yearly, "high": high}
    if history is None:
        return paths

    def faded(start: float) -> list[float]:
        terminal = base.terminal_growth_rate
        return [start + (terminal - start) * (year - 1) / 5 for year in range(1, 6)]

    growth = [year.revenue_growth for year in base.forecast_years]
    margin = [year.operating_margin for year in base.forecast_years]
    # Base growth is a CAGR and base margin an average over years the history
    # covers, so the extremes bracket them; min/max keeps that true after clamps.
    paths["revenue_growth"] = {
        "low": [min(a, b) for a, b in zip(faded(history.low_growth), growth)],
        "base": growth,
        "high": [max(a, b) for a, b in zip(faded(history.high_growth), growth)],
    }
    paths["operating_margin"] = {
        "low": [min(history.low_margin, m) for m in margin],
        "base": margin,
        "high": [max(history.high_margin, m) for m in margin],
    }
    return paths


def apply_scenarios(
    base: DcfAssumptions,
    paths: ScenarioPaths,
    chosen: dict[ValuationAssumptionId, ScenarioId],
) -> DcfAssumptions:
    """Base assumptions with each chosen assumption replaced by its path."""
    years = []
    for index, year in enumerate(base.forecast_years):
        update = {
            FIELDS[assumption]: paths[assumption][scenario][index]
            for assumption, scenario in chosen.items()
        }
        years.append(year.model_copy(update=update))
    return base.model_copy(update={"forecast_years": years})
