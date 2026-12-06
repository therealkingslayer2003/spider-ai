"""Two-stage FCFF DCF, sensitivity grid, and reverse DCF: pure functions."""

from dataclasses import dataclass

from app.domain.schemas.asset_thesis import DcfAssumptions, DcfForecastAssumptions

_SOLVER_LOW, _SOLVER_HIGH, _SOLVER_STEPS = -0.5, 1.0, 80


@dataclass(frozen=True)
class EquityBridge:
    total_debt: float | None
    cash: float | None
    shares: float | None


@dataclass(frozen=True)
class DcfOutcome:
    fcff: list[float]
    terminal_value: float
    enterprise_value: float
    equity_value: float | None
    value_per_share: float | None


def run_dcf(
    revenue_base: float, assumptions: DcfAssumptions, bridge: EquityBridge
) -> DcfOutcome:
    rate, terminal = assumptions.discount_rate, assumptions.terminal_growth_rate
    if terminal >= rate:
        raise ValueError("Terminal growth must be below the discount rate.")
    revenue, fcff, present = revenue_base, [], 0.0
    for year in assumptions.forecast_years:
        revenue *= 1 + year.revenue_growth
        flow = _fcff(revenue, year)
        fcff.append(flow)
        present += flow / (1 + rate) ** year.year
    terminal_value = fcff[-1] * (1 + terminal) / (rate - terminal)
    enterprise = present + terminal_value / (1 + rate) ** 5
    equity = (
        enterprise - bridge.total_debt + bridge.cash
        if bridge.total_debt is not None and bridge.cash is not None
        else None
    )
    per_share = (
        equity / bridge.shares
        if equity is not None and bridge.shares is not None and bridge.shares > 0
        else None
    )
    return DcfOutcome(fcff, terminal_value, enterprise, equity, per_share)


def _fcff(revenue: float, year: DcfForecastAssumptions) -> float:
    operating_income = revenue * year.operating_margin
    return (
        operating_income * (1 - year.tax_rate)
        + revenue * year.depreciation_and_amortization_to_revenue
        - revenue * year.capital_expenditures_to_revenue
        - revenue * year.change_in_working_capital_to_revenue
    )


def sensitivity_grid(
    revenue_base: float,
    assumptions: DcfAssumptions,
    bridge: EquityBridge,
    *,
    rate_step: float,
    growth_step: float,
) -> list[tuple[float, float, float | None]]:
    """(discount rate, terminal growth, value per share) around the base inputs."""
    points = []
    for rate in (
        assumptions.discount_rate - rate_step,
        assumptions.discount_rate,
        assumptions.discount_rate + rate_step,
    ):
        for growth in (
            assumptions.terminal_growth_rate - growth_step,
            assumptions.terminal_growth_rate,
            assumptions.terminal_growth_rate + growth_step,
        ):
            if growth >= rate:
                points.append((rate, growth, None))
                continue
            varied = assumptions.model_copy(
                update={"discount_rate": rate, "terminal_growth_rate": growth}
            )
            points.append(
                (rate, growth, run_dcf(revenue_base, varied, bridge).value_per_share)
            )
    return points


def implied_revenue_growth(
    revenue_base: float,
    assumptions: DcfAssumptions,
    bridge: EquityBridge,
    price: float,
) -> float | None:
    """Constant years 1-5 growth at which the model value equals the price."""

    def gap(growth: float) -> float | None:
        years = [
            year.model_copy(update={"revenue_growth": growth})
            for year in assumptions.forecast_years
        ]
        varied = assumptions.model_copy(update={"forecast_years": years})
        value = run_dcf(revenue_base, varied, bridge).value_per_share
        return None if value is None else value - price

    low, high = gap(_SOLVER_LOW), gap(_SOLVER_HIGH)
    if low is None or high is None or low * high > 0:
        return None
    lo, hi = _SOLVER_LOW, _SOLVER_HIGH
    for _ in range(_SOLVER_STEPS):
        middle = (lo + hi) / 2
        value = gap(middle)
        if value is None:
            return None
        if (value > 0) == (high > 0):
            hi = middle
        else:
            lo = middle
    return (lo + hi) / 2
