"""Current-position metrics, all computed in code from prepared data.

Four separate readings, never one verdict:

- business health: latest fiscal year growth, margins, free cash flow, leverage;
- valuation: price against the model range, and the price-implied growth;
- recent changes: latest quarter against the same quarter a year earlier;
- price context: 52-week closing range, drawdown, trailing dividends.

T5 writes one plain-language sentence per reading; it never computes these.
A figure that cannot be computed is returned with ``unavailable_reason``.
"""

from datetime import date, datetime, timedelta

from app.agents.asset_thesis.state import PositionMetrics, PreparedThesisData
from app.agents.asset_thesis.valuation.label import model_range
from app.domain.schemas.asset_thesis import (
    PositionMetric,
    ThesisFinancialInput,
    ThesisValuation,
)

_YEAR = timedelta(days=365)
_MIN_HISTORY = timedelta(days=330)


def compute_position_metrics(
    prepared: PreparedThesisData, valuation: ThesisValuation, as_of: datetime
) -> PositionMetrics:
    return PositionMetrics(
        business_health=_business_health(prepared),
        valuation=_valuation(valuation),
        recent_changes=_recent_changes(prepared),
        price_context=_price_context(prepared, as_of),
    )


def _metric(
    name: str,
    value: float | None,
    unit: str,
    *,
    period_end: date | None = None,
    evidence_ids: list[str] | None = None,
    reason: str = "",
) -> PositionMetric:
    if value is None:
        return PositionMetric(
            metric=name,
            value=None,
            unavailable_reason=reason or "Inputs are unavailable.",
            unit=unit,
            period_end=period_end,
            evidence_ids=[],
        )
    return PositionMetric(
        metric=name,
        value=value,
        unit=unit,
        period_end=period_end,
        evidence_ids=list(dict.fromkeys(evidence_ids or [])),
    )


def _available(*items: ThesisFinancialInput | None) -> bool:
    return all(item is not None and item.value is not None for item in items)


def _evidence(*items: ThesisFinancialInput | None) -> list[str]:
    return [e for item in items if item is not None for e in item.evidence_ids]


def _change(
    name: str,
    current: ThesisFinancialInput | None,
    prior: ThesisFinancialInput | None,
    period_end: date | None,
) -> PositionMetric:
    if not _available(current, prior):
        return _metric(name, None, "ratio", period_end=period_end)
    if prior.value <= 0:
        return _metric(
            name,
            None,
            "ratio",
            period_end=period_end,
            reason="The prior-period value is not positive.",
        )
    return _metric(
        name,
        current.value / prior.value - 1,
        "ratio",
        period_end=period_end,
        evidence_ids=_evidence(current, prior),
    )


def _margin(
    name: str,
    numerator: ThesisFinancialInput | None,
    revenue: ThesisFinancialInput | None,
    period_end: date | None,
) -> PositionMetric:
    if not _available(numerator, revenue):
        return _metric(name, None, "ratio", period_end=period_end)
    if revenue.value <= 0:
        return _metric(
            name,
            None,
            "ratio",
            period_end=period_end,
            reason="Revenue is not positive.",
        )
    return _metric(
        name,
        numerator.value / revenue.value,
        "ratio",
        period_end=period_end,
        evidence_ids=_evidence(numerator, revenue),
    )


def _business_health(prepared: PreparedThesisData) -> list[PositionMetric]:
    financials = prepared.financials
    if financials is None or len(financials.fiscal_year_ends) < 1:
        reason = "SEC Company Facts are unavailable."
        names = (
            ("revenue_growth_latest_fiscal_year", "ratio"),
            ("operating_margin_latest_fiscal_year", "ratio"),
            ("free_cash_flow_latest_fiscal_year", "USD"),
            ("free_cash_flow_margin_latest_fiscal_year", "ratio"),
            ("net_debt_latest", "USD"),
            ("net_debt_to_operating_income", "ratio"),
        )
        return [_metric(n, None, u, reason=reason) for n, u in names] + [_dilution()]

    annual = {(i.metric, i.period_end): i for i in financials.annual}
    ends = financials.fiscal_year_ends
    latest = ends[0]
    prior = ends[1] if len(ends) > 1 else None

    def get(metric: str, end: date | None) -> ThesisFinancialInput | None:
        return annual.get((metric, end)) if end is not None else None

    revenue, operating_income = get("revenue", latest), get("operating_income", latest)
    operating_cash, capex = (
        get("net_cash_from_operating_activities", latest),
        get("capital_expenditures", latest),
    )
    metrics = [
        _change(
            "revenue_growth_latest_fiscal_year",
            revenue,
            get("revenue", prior),
            latest,
        ),
        _margin(
            "operating_margin_latest_fiscal_year", operating_income, revenue, latest
        ),
    ]
    if _available(operating_cash, capex):
        fcf = operating_cash.value - capex.value
        fcf_evidence = _evidence(operating_cash, capex)
        metrics.append(
            _metric(
                "free_cash_flow_latest_fiscal_year",
                fcf,
                "USD",
                period_end=latest,
                evidence_ids=fcf_evidence,
            )
        )
        if _available(revenue) and revenue.value > 0:
            metrics.append(
                _metric(
                    "free_cash_flow_margin_latest_fiscal_year",
                    fcf / revenue.value,
                    "ratio",
                    period_end=latest,
                    evidence_ids=[*fcf_evidence, *_evidence(revenue)],
                )
            )
        else:
            metrics.append(
                _metric(
                    "free_cash_flow_margin_latest_fiscal_year",
                    None,
                    "ratio",
                    period_end=latest,
                    reason="Revenue is unavailable or not positive.",
                )
            )
    else:
        reason = "Operating cash flow or capital expenditures are unavailable."
        metrics += [
            _metric(
                "free_cash_flow_latest_fiscal_year",
                None,
                "USD",
                period_end=latest,
                reason=reason,
            ),
            _metric(
                "free_cash_flow_margin_latest_fiscal_year",
                None,
                "ratio",
                period_end=latest,
                reason=reason,
            ),
        ]
    metrics += _leverage(financials.balance_sheet, operating_income)
    metrics.append(_dilution())
    return metrics


def _leverage(
    balance_sheet: list[ThesisFinancialInput],
    operating_income: ThesisFinancialInput | None,
) -> list[PositionMetric]:
    by_date: dict[date, dict[str, ThesisFinancialInput]] = {}
    for item in balance_sheet:
        if item.value is not None:
            by_date.setdefault(item.period_end, {})[item.metric] = item
    dated = [
        (day, items)
        for day, items in sorted(by_date.items(), reverse=True)
        if "total_debt" in items and "cash_and_cash_equivalents" in items
    ]
    if not dated:
        reason = "Total debt or cash is unavailable."
        return [
            _metric("net_debt_latest", None, "USD", reason=reason),
            _metric("net_debt_to_operating_income", None, "ratio", reason=reason),
        ]
    day, items = dated[0]
    debt, cash = items["total_debt"], items["cash_and_cash_equivalents"]
    net_debt = debt.value - cash.value
    metrics = [
        _metric(
            "net_debt_latest",
            net_debt,
            "USD",
            period_end=day,
            evidence_ids=_evidence(debt, cash),
        )
    ]
    if _available(operating_income) and operating_income.value > 0:
        metrics.append(
            _metric(
                "net_debt_to_operating_income",
                net_debt / operating_income.value,
                "ratio",
                period_end=day,
                evidence_ids=_evidence(debt, cash, operating_income),
            )
        )
    else:
        metrics.append(
            _metric(
                "net_debt_to_operating_income",
                None,
                "ratio",
                period_end=day,
                reason="Operating income is unavailable or not positive.",
            )
        )
    return metrics


def _dilution() -> PositionMetric:
    return _metric(
        "share_count_change_one_year",
        None,
        "ratio",
        reason=(
            "Only the latest share count is normalized; share-count history is "
            "not available in v1."
        ),
    )


def _valuation(valuation: ThesisValuation) -> list[PositionMetric]:
    price = valuation.reference_price
    price_metric = _metric(
        "reference_price",
        price.value,
        "USD_per_share",
        evidence_ids=price.evidence_ids,
        reason=price.unavailable_reason or "",
    )
    if valuation.applicability == "not_applicable":
        reason = valuation.not_applicable_reason or "The model does not apply."
        return [
            price_metric,
            _metric("model_range_low", None, "USD_per_share", reason=reason),
            _metric("model_range_high", None, "USD_per_share", reason=reason),
        ]

    implied = valuation.price_implied_view
    model_evidence = (
        implied.evidence_ids
        if implied is not None
        else [e for item in valuation.historical_base for e in item.evidence_ids]
    )
    values = [p.intrinsic_value_per_share.value for p in valuation.sensitivity]
    value_range = model_range(values)
    range_reason = valuation.assumptions_unavailable_reason or (
        "No sensitivity point produced a positive value per share."
    )
    results = valuation.calculated_results
    metrics = [
        price_metric,
        _metric(
            "model_range_low",
            value_range[0] if value_range else None,
            "USD_per_share",
            evidence_ids=model_evidence,
            reason=range_reason,
        ),
        _metric(
            "model_range_high",
            value_range[1] if value_range else None,
            "USD_per_share",
            evidence_ids=model_evidence,
            reason=range_reason,
        ),
        _metric(
            "model_value_per_share_base",
            results.intrinsic_value_per_share.value,
            "USD_per_share",
            evidence_ids=model_evidence,
            reason=results.intrinsic_value_per_share.unavailable_reason or "",
        ),
        _metric(
            "base_value_vs_price",
            results.upside_downside.value,
            "ratio",
            evidence_ids=[*model_evidence, *price.evidence_ids],
            reason=results.upside_downside.unavailable_reason or "",
        ),
    ]
    if implied is None:
        reason = valuation.price_implied_unavailable_reason or ""
        metrics += [
            _metric("price_implied_revenue_growth", None, "ratio", reason=reason),
            _metric("historical_revenue_growth", None, "ratio", reason=reason),
        ]
    else:
        history = implied.historical_revenue_growth
        metrics += [
            _metric(
                "price_implied_revenue_growth",
                implied.implied_annual_revenue_growth,
                "ratio",
                evidence_ids=implied.evidence_ids,
            ),
            _metric(
                "historical_revenue_growth",
                history.value,
                "ratio",
                evidence_ids=implied.evidence_ids,
                reason=history.unavailable_reason or "",
            ),
        ]
    return metrics


def _recent_changes(prepared: PreparedThesisData) -> list[PositionMetric]:
    financials = prepared.financials
    quarterly = financials.quarterly if financials else []
    ends = sorted({item.period_end for item in quarterly}, reverse=True)
    latest = ends[0] if ends else None
    prior = ends[1] if len(ends) > 1 else None
    by_key = {(i.metric, i.period_end): i for i in quarterly}

    def get(metric: str, end: date | None) -> ThesisFinancialInput | None:
        return by_key.get((metric, end)) if end is not None else None

    return [
        _change(
            "quarter_revenue_growth_year_over_year",
            get("revenue", latest),
            get("revenue", prior),
            latest,
        ),
        _change(
            "quarter_operating_income_growth_year_over_year",
            get("operating_income", latest),
            get("operating_income", prior),
            latest,
        ),
        _margin(
            "quarter_operating_margin",
            get("operating_income", latest),
            get("revenue", latest),
            latest,
        ),
        _margin(
            "quarter_operating_margin_prior_year",
            get("operating_income", prior),
            get("revenue", prior),
            prior,
        ),
        _change(
            "quarter_net_income_growth_year_over_year",
            get("net_income", latest),
            get("net_income", prior),
            latest,
        ),
    ]


def _price_context(
    prepared: PreparedThesisData, as_of: datetime
) -> list[PositionMetric]:
    names = (
        ("high_52_week_close", "USD_per_share"),
        ("low_52_week_close", "USD_per_share"),
        ("drawdown_from_52_week_high", "ratio"),
        ("position_in_52_week_range", "ratio"),
        ("dividends_per_share_trailing_12_months", "USD_per_share"),
        ("dividend_yield_trailing_12_months", "ratio"),
    )
    market = prepared.market_data
    if market is None or market.quote is None or market.history_evidence is None:
        reason = "Market price or daily history is unavailable."
        return [_metric(n, None, u, reason=reason) for n, u in names]
    today = as_of.date()
    window = [bar for bar in market.daily_history if today - _YEAR < bar.day <= today]
    if not window or today - window[0].day < _MIN_HISTORY:
        reason = "Less than a year of daily history is available."
        return [_metric(n, None, u, reason=reason) for n, u in names]

    price = market.quote.price
    evidence = [market.history_evidence.evidence_id, market.quote.evidence.evidence_id]
    closes = [bar.close for bar in window]
    high, low = max(closes), min(closes)
    dividends = sum(bar.dividend for bar in window)
    position = (price - low) / (high - low) if high > low else None
    return [
        _metric("high_52_week_close", high, "USD_per_share", evidence_ids=evidence),
        _metric("low_52_week_close", low, "USD_per_share", evidence_ids=evidence),
        _metric(
            "drawdown_from_52_week_high",
            price / high - 1,
            "ratio",
            evidence_ids=evidence,
        ),
        _metric(
            "position_in_52_week_range",
            position,
            "ratio",
            evidence_ids=evidence,
            reason="The 52-week high and low are equal.",
        ),
        _metric(
            "dividends_per_share_trailing_12_months",
            dividends,
            "USD_per_share",
            evidence_ids=evidence,
        ),
        _metric(
            "dividend_yield_trailing_12_months",
            dividends / price,
            "ratio",
            evidence_ids=evidence,
        ),
    ]
