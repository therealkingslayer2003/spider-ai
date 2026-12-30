"""One plain sentence per position metric, with its period spelled out.

Live runs copied internal names into the thesis and misread two figures: the
balance of estimate revisions as a percentage cut, and the place in the 52-week
range as a distance from the low. Code now words every figure.
"""

import re

from app.domain.schemas.asset_thesis import PositionMetric
from app.workflows.asset_thesis.baseline import money

_NAMES = {
    "revenue_growth_latest_fiscal_year": "Revenue growth in {year}",
    "operating_margin_latest_fiscal_year": "Operating margin in {year}",
    "free_cash_flow_latest_fiscal_year": "Free cash flow in {year}",
    "free_cash_flow_margin_latest_fiscal_year": (
        "Free cash flow as a share of revenue in {year}"
    ),
    "net_debt_latest": "Debt minus cash at {end}",
    "share_count_change_one_year": "Change in share count over one year",
    "quarter_revenue_growth_year_over_year": (
        "Revenue growth in the quarter ended {end}, against the same quarter a "
        "year earlier"
    ),
    "quarter_operating_income_growth_year_over_year": (
        "Operating income growth in the quarter ended {end}, against the same "
        "quarter a year earlier"
    ),
    "quarter_net_income_growth_year_over_year": (
        "Net income growth in the quarter ended {end}, against the same quarter a "
        "year earlier"
    ),
    "quarter_operating_margin": "Operating margin in the quarter ended {end}",
    "quarter_operating_margin_prior_year": (
        "Operating margin in the quarter ended {end} (a year earlier)"
    ),
    "reference_price": "Share price",
    "analyst_median_target": "Median analyst price target",
    "high_52_week_close": "Highest close in 52 weeks",
    "low_52_week_close": "Lowest close in 52 weeks",
    "drawdown_from_52_week_high": "Distance from the 52-week high",
    "dividends_per_share_trailing_12_months": "Dividends paid over 12 months",
    "dividend_yield_trailing_12_months": "Dividend yield over 12 months",
    "options_implied_move": (
        "Move in either direction that option prices imply around the next results"
    ),
    "typical_earnings_move": "Typical past move on results day",
}
_REVISIONS = "eps_revision_balance_30_days"
_REVISIONS_CLEAR = 0.2
_RANGE = "position_in_52_week_range"


def describe_metric(metric: PositionMetric) -> str:
    """``name: value`` in plain words; unavailable figures keep their reason."""
    name, _, period = metric.metric.partition(" (")
    value = metric.value
    if value is not None and name == _REVISIONS:
        return f"In the last 30 days {_revisions(value)}."
    if value is not None and name == _RANGE:
        return (
            f"The share price is {value * 100:.0f}% of the way up from its 52-week "
            "low to its 52-week high."
        )
    end = metric.period_end
    label = _NAMES.get(name, name.replace("_", " ").capitalize()).format(
        year=f"FY{end.year} (year ended {end})" if end else "the latest fiscal year",
        end=end or "the latest quarter",
    )
    if period:
        label += f" ({period}"
    return f"{label}: {format_metric_value(metric)}"


def plain_name(metric: PositionMetric) -> str:
    name = describe_metric(metric).split(":")[0]
    return re.sub(r"^In the last 30 days.*", "Recent estimate revisions", name)


def _revisions(balance: float) -> str:
    if balance > _REVISIONS_CLEAR:
        return (
            "analysts raised their estimates of this year's EPS more often than they "
            "cut them"
        )
    if balance < -_REVISIONS_CLEAR:
        return (
            "analysts cut their estimates of this year's EPS more often than they "
            "raised them"
        )
    return "analysts raised and cut their estimates of this year's EPS about equally"


def format_metric_value(metric: PositionMetric) -> str:
    value = metric.value
    if value is None:
        return f"unavailable ({metric.unavailable_reason})"
    if metric.unit == "ratio":
        return f"{value * 100:.1f}%"
    if metric.unit == "rate_difference":
        return f"{value * 100:+.1f} percentage points"
    if metric.unit == "multiple":
        return f"{value:.2f}x"
    if metric.unit == "count":
        return f"{value:g}"
    if metric.unit == "USD_per_share":
        return f"${value:,.2f} per share"
    if metric.unit == "shares":
        return f"{value:,.0f} shares"
    return money(value, "USD")
