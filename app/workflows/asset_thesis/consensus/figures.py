"""Consensus figures and the public market-expectations section, in code.

The stance items are this and next fiscal year's revenue and EPS. Years come
from the revenue path, which places analysts' "current year" on the issuer's
SEC fiscal calendar; without a reported year there is no calendar, so no item.
"""

from app.domain.schemas.asset_thesis import (
    ConsensusFigure,
    ConsensusFreshness,
    GuidanceItem,
    StanceItemId,
    ThesisMarketExpectations,
    ThesisReferencePrice,
)
from app.domain.schemas.market_expectations import AnalystEstimate
from app.workflows.asset_thesis.consensus.comparison import consensus_eps_basis
from app.workflows.asset_thesis.state import PreparedThesisData

_PERIODS = {"current_year": 1, "next_year": 2}


def consensus_figures(prepared: PreparedThesisData) -> list[ConsensusFigure]:
    """One figure per stance item that has a consensus on a known fiscal year."""
    expectations = prepared.expectations
    if expectations is None or expectations.revenue_path is None:
        return []
    reported = [
        p.fiscal_year
        for p in expectations.revenue_path.points
        if p.source == "reported"
    ]
    if not reported:
        return []
    latest = max(reported)
    ids = [
        e.evidence_id for e in expectations.evidence if e.view == "analyst_estimates"
    ]
    consensus_points = {
        p.fiscal_year: p
        for p in expectations.revenue_path.points
        if p.source == "consensus"
    }
    figures: list[ConsensusFigure] = []
    for period, offset in _PERIODS.items():
        point = consensus_points.get(latest + offset)
        if point is not None and point.low is not None and point.high is not None:
            figures.append(
                ConsensusFigure(
                    item=f"revenue_{period}",  # type: ignore[arg-type]
                    fiscal_year=latest + offset,
                    unit="USD",
                    average=point.revenue,
                    low=point.low,
                    high=point.high,
                    analysts=point.analysts or 1,
                    # Last year's total still includes a business since sold.
                    growth=None
                    if period == "current_year" and _revenue_restated(prepared)
                    else point.growth,
                    evidence_ids=list(point.evidence_ids),
                )
            )
    eps = {
        e.period: e
        for e in expectations.estimates
        if e.metric == "eps" and e.period in _PERIODS
    }
    current = eps.get("current_year")
    basis = consensus_eps_basis(prepared, current.year_ago if current else None)
    crosses_basis = basis == "gaap" and _leaves_out_one_off(prepared, current)
    if crosses_basis:
        basis = "adjusted"
    for period, offset in _PERIODS.items():
        estimate = eps.get(period)
        if estimate is None:
            continue
        figures.append(
            ConsensusFigure(
                item=f"eps_{period}",  # type: ignore[arg-type]
                fiscal_year=latest + offset,
                unit="USD_per_share",
                average=estimate.average,
                low=estimate.low,
                high=estimate.high,
                analysts=estimate.analysts,
                growth=(
                    None
                    if crosses_basis and period == "current_year"
                    else _eps_growth(estimate, current, period)
                ),
                eps_basis=basis,
                evidence_ids=ids,
            )
        )
    order = list(_ITEM_ORDER)
    return sorted(figures, key=lambda f: order.index(f.item))


_ITEM_ORDER: tuple[StanceItemId, ...] = (
    "revenue_current_year",
    "revenue_next_year",
    "eps_current_year",
    "eps_next_year",
)


def _revenue_restated(prepared: PreparedThesisData) -> bool:
    financials = prepared.financials
    return financials is not None and "revenue" in financials.restated_metrics


def _leaves_out_one_off(
    prepared: PreparedThesisData, current: AnalystEstimate | None
) -> bool:
    """Months reported so far already pass the highest full-year estimate.

    Last year's EPS matches the reported one, so the basis looks like GAAP, but
    analysts cannot be counting this year's gain (a business sold, for example).
    """
    financials = prepared.financials
    if financials is None or current is None:
        return False
    so_far = max(
        (i for i in financials.year_to_date if i.metric == "eps_diluted"),
        key=lambda i: i.period_end,
        default=None,
    )
    return (
        so_far is not None
        and so_far.value is not None
        and current.high > 0
        and so_far.value > current.high
    )


def _eps_growth(
    estimate: AnalystEstimate, current: AnalystEstimate | None, period: str
) -> float | None:
    """Growth within one source: the provider's own prior-year EPS base."""
    if period == "current_year":
        base = estimate.year_ago
    else:
        base = current.average if current else None
    if not base or base <= 0:
        return None
    return estimate.average / base - 1


def reference_price(prepared: PreparedThesisData) -> ThesisReferencePrice:
    market = prepared.market_data
    quote = market.quote if market else None
    if quote is None:
        return ThesisReferencePrice(
            value=None,
            unavailable_reason="No market price is available for as_of.",
            as_of=None,
            evidence_ids=[],
        )
    return ThesisReferencePrice(
        value=quote.price,
        as_of=quote.price_as_of,
        evidence_ids=[quote.evidence.evidence_id],
    )


def build_market_expectations(
    prepared: PreparedThesisData,
    figures: list[ConsensusFigure],
    guidance: list[GuidanceItem],
    freshness: ConsensusFreshness,
) -> ThesisMarketExpectations:
    expectations = prepared.expectations
    targets_ids = (
        [e.evidence_id for e in expectations.evidence if e.view == "analyst_targets"]
        if expectations
        else []
    )
    limitations = list(expectations.gaps) if expectations else []
    if expectations is None:
        limitations.append("No market expectations data is available.")
    elif not figures:
        limitations.append(
            "No analyst consensus could be placed on a reported fiscal year, so "
            "the thesis takes no stance against consensus."
        )
    return ThesisMarketExpectations(
        reference_price=reference_price(prepared),
        analyst_targets=expectations.targets if expectations else None,
        revenue_path=expectations.revenue_path if expectations else None,
        consensus=figures,
        readings=list(expectations.readings) if expectations else [],
        guidance=guidance,
        freshness=freshness,
        evidence_ids=targets_ids if expectations and expectations.targets else [],
        limitations=list(dict.fromkeys(limitations)),
    )
