"""Current multiples compared with the company's own history, in code.

History uses month-end closes from the daily price history. Each month uses the
latest fiscal year whose 10-K was likely public by then (fiscal year end plus a
filing lag). Share count, debt, and cash are the latest values for every month
because Company Facts give no reliable per-month history; that limitation is
returned with the result.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import median

from app.domain.schemas.asset_thesis import FinancialValue, HistoricalMultiple
from app.domain.schemas.thesis_data import PreparedFinancials, PreparedMarketData

_FILING_LAG = timedelta(days=75)
_MIN_MONTHS = 12
_METRICS = {
    "price_to_earnings": "net_income",
    "ev_to_ebit": "operating_income",
    "ev_to_revenue": "revenue",
}


@dataclass
class MultiplesResult:
    multiples: list[HistoricalMultiple]
    notes: list[str] = field(default_factory=list)


def own_history_multiples(
    financials: PreparedFinancials | None,
    market: PreparedMarketData | None,
) -> MultiplesResult:
    if financials is None or market is None or market.quote is None:
        return MultiplesResult([], ["Multiples need Company Facts and a price."])
    latest = _latest_instants(financials)
    shares, debt, cash = (
        latest.get(m)
        for m in ("shares_outstanding", "total_debt", "cash_and_cash_equivalents")
    )
    if shares is None or shares.value is None or shares.value <= 0:
        return MultiplesResult([], ["Multiples need the shares outstanding."])
    annual = {(i.metric, i.period_end): i for i in financials.annual}
    ends = sorted(financials.fiscal_year_ends)
    month_closes = _month_end_closes(market)
    has_bridge = all(
        item is not None and item.value is not None for item in (debt, cash)
    )
    bridge = (debt.value - cash.value) if has_bridge else None

    multiples = []
    for name, metric in _METRICS.items():
        uses_ev = name != "price_to_earnings"
        base_ids = [*shares.evidence_ids, market.quote.evidence.evidence_id]
        if uses_ev and bridge is None:
            continue
        if uses_ev:
            base_ids += [*debt.evidence_ids, *cash.evidence_ids]
        latest_fy = annual.get((metric, ends[-1])) if ends else None
        current = _multiple(
            market.quote.price, shares.value, bridge if uses_ev else 0.0, latest_fy
        )
        history: list[tuple[date, float]] = []
        for month_end, close in month_closes:
            known = [end for end in ends if end + _FILING_LAG <= month_end]
            if not known:
                continue
            value = _multiple(
                close,
                shares.value,
                bridge if uses_ev else 0.0,
                annual.get((metric, known[-1])),
            )
            if value is not None:
                history.append((month_end, value))
        evidence = list(
            dict.fromkeys(
                [
                    *base_ids,
                    *(
                        e
                        for end in ends
                        if (item := annual.get((metric, end))) is not None
                        for e in item.evidence_ids
                    ),
                    *(
                        [market.history_evidence.evidence_id]
                        if market.history_evidence and history
                        else []
                    ),
                ]
            )
        )
        enough = len(history) >= _MIN_MONTHS
        multiples.append(
            HistoricalMultiple(
                metric=name,
                current=_financial(
                    current,
                    "The latest fiscal-year input is unavailable or not positive.",
                ),
                historical_median=_financial(
                    median(v for _, v in history) if enough else None,
                    f"Fewer than {_MIN_MONTHS} months of comparable history.",
                ),
                history_start=history[0][0] if enough else None,
                history_end=history[-1][0] if enough else None,
                evidence_ids=evidence,
            )
        )
    notes = (
        [
            "Historical multiples use the latest share count, debt, and cash for "
            "every month."
        ]
        if multiples
        else []
    )
    if bridge is None:
        notes.append("EV multiples are omitted: total debt or cash is unavailable.")
    return MultiplesResult(multiples, notes)


def _multiple(price, shares, net_debt, fundamental) -> float | None:
    if fundamental is None or fundamental.value is None or fundamental.value <= 0:
        return None
    return (price * shares + net_debt) / fundamental.value


def _financial(value: float | None, reason: str) -> FinancialValue:
    if value is None:
        return FinancialValue(value=None, unavailable_reason=reason)
    return FinancialValue(value=value)


def _latest_instants(financials: PreparedFinancials) -> dict:
    latest: dict = {}
    for item in financials.balance_sheet:
        current = latest.get(item.metric)
        if item.value is not None and (
            current is None or item.period_end > current.period_end
        ):
            latest[item.metric] = item
    return latest


def _month_end_closes(market: PreparedMarketData) -> list[tuple[date, float]]:
    closes: dict[tuple[int, int], tuple[date, float]] = {}
    for bar in market.daily_history:
        closes[(bar.day.year, bar.day.month)] = (bar.day, bar.close)
    return [closes[key] for key in sorted(closes)]
