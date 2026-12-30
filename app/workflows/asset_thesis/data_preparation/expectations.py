"""The multi-view baseline, computed in code from a stored snapshot.

Views: analysts' price targets (bull / median / bear), analysts' estimates and
their recent revisions, rating counts, the options-implied earnings move,
short interest, and how far the stock usually moved on past earnings releases.

Point in time: target changes are filtered by announcement time, so they work
for any as_of. Estimates, ratings, options and short interest are snapshots
with no history; they are used only when the snapshot was taken on the as_of
day. Past earnings moves come from 8-K Item 2.02 filings and daily closes.

Units: price targets are converted to the price feed's share units (yfinance
prices are adjusted for every split up to today), and revenue estimates are
placed on the issuer's SEC fiscal calendar (``revenue_path``).
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from statistics import median, quantiles
from typing import Any

from app.domain.schemas.asset_thesis import MarketExpectationsEvidence
from app.domain.schemas.market_expectations import (
    AnalystEstimate,
    AnalystTargetAction,
    ExpectationReading,
    ExpectationsSnapshot,
    PastEarningsMove,
    RevenuePath,
    RevenuePoint,
    StockSplit,
    StraddleQuote,
    TargetSummary,
)
from app.domain.schemas.thesis_data import (
    PreparedExpectations,
    PreparedFinancials,
    PreparedMarketData,
)
from app.workflows.asset_thesis.data_preparation.freshness import EASTERN

_PAGES = {
    "analyst_targets": "analysis",
    "analyst_estimates": "analysis",
    "analyst_ratings": "analysis",
    "options_implied_move": "options",
    "short_interest": "key-statistics",
}


@dataclass(frozen=True)
class ExpectationsPolicy:
    target_window_days: int
    split_min_firms: int
    max_option_spread: float
    earnings_moves: int
    revenue_base_tolerance: float

    def __post_init__(self) -> None:
        if self.split_min_firms < 4:
            raise ValueError("A bull/bear split needs at least four firms.")
        if not 0 < self.max_option_spread <= 1:
            raise ValueError("The option spread limit must be in (0, 1].")
        if not 0 <= self.revenue_base_tolerance < 0.1:
            raise ValueError("The revenue base tolerance must be in [0, 0.1).")


def build_expectations(
    *,
    asset: str,
    as_of: datetime,
    snapshot: ExpectationsSnapshot | None,
    filings: list[dict[str, Any]],
    market: PreparedMarketData | None,
    financials: PreparedFinancials | None,
    policy: ExpectationsPolicy,
) -> PreparedExpectations:
    gaps: list[str] = list(snapshot.gaps) if snapshot else []
    price = market.quote.price if market and market.quote else None
    if snapshot is None:
        gaps.append("No expectations snapshot is available.")
    same_day = snapshot is not None and _day(snapshot.observed_at) == _day(as_of)
    if snapshot is not None and not same_day:
        gaps.append(
            "Analyst estimates, ratings, options and short interest have no history; "
            "only target changes and past earnings moves apply to this as_of."
        )

    evidence: dict[str, MarketExpectationsEvidence] = {}

    def cite(view: str) -> list[str]:
        assert snapshot is not None
        record = MarketExpectationsEvidence(
            evidence_id=(
                f"expectations:{snapshot.provider}:{asset}:{view}:"
                f"{snapshot.observed_at.isoformat()}"
            ),
            url=f"https://finance.yahoo.com/quote/{asset}/{_PAGES[view]}",
            retrieved_at=snapshot.observed_at,
            provider=snapshot.provider,
            view=view,  # type: ignore[arg-type]
            observed_at=snapshot.observed_at,
        )
        evidence[record.evidence_id] = record
        return [record.evidence_id]

    targets = (
        summarize_targets(
            split_adjusted(snapshot.target_actions, snapshot.splits), as_of, policy
        )
        if snapshot
        else None
    )
    if snapshot is not None and targets is None:
        gaps.append(
            f"No analyst published a price target in the {policy.target_window_days} "
            "days before as_of."
        )
    estimates = snapshot.estimates if same_day and snapshot else []
    revisions = snapshot.revisions if same_day and snapshot else []
    ratings = snapshot.ratings if same_day and snapshot else None
    short = snapshot.short_interest if same_day and snapshot else None
    straddles = snapshot.straddles if same_day and snapshot else []
    move, move_reason = implied_move(
        straddles, snapshot.earnings_on if snapshot else None, price, as_of, policy
    )
    if move_reason and (straddles or move is not None):
        gaps.append(move_reason)
    history_ids = (
        [market.history_evidence.evidence_id]
        if market and market.history_evidence
        else []
    )
    past = past_earnings_moves(filings, market, as_of, policy.earnings_moves)

    estimates_ids = cite("analyst_estimates") if estimates else []
    path = revenue_path(estimates, financials, policy, estimates_ids)
    if path is None and estimates:
        gaps.append("Revenue estimates cannot be placed on a reported fiscal year.")
    if path is not None and path.basis == "mismatch" and path.basis_note:
        gaps.append(path.basis_note)

    readings = _readings(
        price=price,
        targets=targets,
        targets_ids=cite("analyst_targets") if targets else [],
        path=path,
        estimates_ids=estimates_ids,
        revisions=revisions,
        implied=move,
        implied_reason=move_reason,
        options_ids=cite("options_implied_move") if move is not None else [],
        past=past,
        history_ids=history_ids,
        short=short,
        short_ids=cite("short_interest") if short else [],
        policy=policy,
    )
    if ratings is not None:
        cite("analyst_ratings")
    return PreparedExpectations(
        provider=snapshot.provider if snapshot else "none",
        observed_at=snapshot.observed_at if snapshot else None,
        reference_price=price,
        targets=targets,
        estimates=estimates,
        revisions=revisions,
        ratings=ratings,
        revenue_path=path,
        implied_move=move,
        straddles=straddles,
        short_interest=short,
        past_earnings_moves=past,
        readings=readings,
        evidence=list(evidence.values()),
        gaps=gaps,
    )


def split_adjusted(
    actions: list[AnalystTargetAction], splits: list[StockSplit]
) -> list[AnalystTargetAction]:
    """Express each target in current share units, like the price feed.

    A target announced before a split is divided by that split's ratio: a
    $1,100 target before a 10-for-1 split means $110 per share today.
    """
    adjusted = []
    for action in actions:
        day = _day(action.announced_at)
        factor = 1.0
        for split in splits:
            if split.day > day:
                factor *= split.ratio
        if factor == 1.0:
            adjusted.append(action)
            continue
        prior = action.prior_price_target
        adjusted.append(
            action.model_copy(
                update={
                    "price_target": action.price_target / factor,
                    "prior_price_target": prior / factor if prior else None,
                }
            )
        )
    return adjusted


def revenue_path(
    estimates: list[AnalystEstimate],
    financials: PreparedFinancials | None,
    policy: ExpectationsPolicy,
    estimates_ids: list[str],
) -> RevenuePath | None:
    """Reported SEC fiscal years followed by consensus years, on one calendar.

    Analysts' "current year" is the year after the fiscal year whose reported
    revenue equals their prior-year base. If no reported year matches, the
    bases differ (a divestiture, a restatement, adjusted revenue, or a year not
    yet filed): estimates are placed after the latest reported year and no
    growth is computed between the two sources.
    """
    reported = _reported_revenue(financials)
    if not reported:
        return None
    years = sorted(reported)
    points = [
        RevenuePoint(
            fiscal_year=year,
            source="reported",
            revenue=reported[year].value,
            growth=reported[year].value / reported[year - 1].value - 1
            if year - 1 in reported
            else None,
            evidence_ids=list(reported[year].evidence_ids),
        )
        for year in years[-3:]
    ]
    consensus = {
        e.period: e
        for e in estimates
        if e.metric == "revenue" and e.period in ("current_year", "next_year")
    }
    current = consensus.get("current_year")
    if current is None:
        return RevenuePath(basis="reported_only", points=points)

    latest = years[-1]
    anchor = _matching_year(current.year_ago, reported, policy)
    note = None
    if anchor is not None and anchor != latest:
        note = (
            f"Analysts' prior year is FY{anchor}, but FY{latest} is already "
            "reported; the estimates look stale."
        )
    elif anchor is None:
        base = f"${current.year_ago:,.0f}" if current.year_ago else "not provided"
        note = (
            f"Analysts' prior-year revenue ({base}) matches no reported fiscal year "
            f"(FY{latest}: ${reported[latest].value:,.0f}); the bases differ, e.g. "
            "a divestiture, a restatement, or a year not yet filed."
        )
    previous = reported[latest].value if note is None else None
    for offset, period in ((1, "current_year"), (2, "next_year")):
        estimate = consensus.get(period)
        if estimate is None:
            break
        points.append(
            RevenuePoint(
                fiscal_year=latest + offset,
                source="consensus",
                revenue=estimate.average,
                low=estimate.low,
                high=estimate.high,
                analysts=estimate.analysts,
                growth=estimate.average / previous - 1 if previous else None,
                evidence_ids=list(estimates_ids),
            )
        )
        previous = estimate.average
    return RevenuePath(
        basis="matched" if note is None else "mismatch",
        basis_note=note,
        points=points,
    )


def _reported_revenue(financials: PreparedFinancials | None) -> dict[int, Any]:
    """Reported annual revenue inputs by fiscal year."""
    if financials is None:
        return {}
    revenue: dict[int, Any] = {}
    for item in [*financials.annual, *financials.history]:
        if item.metric == "revenue" and item.value:
            revenue.setdefault(_fiscal_year(item.period_end), item)
    return revenue


def _matching_year(
    base: float | None, reported: dict[int, Any], policy: ExpectationsPolicy
) -> int | None:
    if not base:
        return None
    for year in sorted(reported, reverse=True):
        if abs(base / reported[year].value - 1) <= policy.revenue_base_tolerance:
            return year
    return None


def _fiscal_year(period_end: date) -> int:
    """A fiscal year ending in the first week of January counts as the prior one."""
    return (period_end - timedelta(days=7)).year


def summarize_targets(
    actions: list[AnalystTargetAction], as_of: datetime, policy: ExpectationsPolicy
) -> TargetSummary | None:
    """Each firm's latest target announced in the window before as_of."""
    start = as_of - timedelta(days=policy.target_window_days)
    latest: dict[str, AnalystTargetAction] = {}
    for action in actions:
        if start <= action.announced_at <= as_of:
            current = latest.get(action.firm)
            if current is None or action.announced_at > current.announced_at:
                latest[action.firm] = action
    if not latest:
        return None
    values = sorted(a.price_target for a in latest.values())
    split = len(values) >= policy.split_min_firms
    quartiles = quantiles(values, n=4, method="inclusive") if split else None
    return TargetSummary(
        firms=len(values),
        window_days=policy.target_window_days,
        low=values[0],
        high=values[-1],
        median=median(values),
        bear=quartiles[0] if quartiles else None,
        bull=quartiles[2] if quartiles else None,
        latest_by_firm=sorted(latest.values(), key=lambda a: a.price_target),
    )


def implied_move(
    straddles: list[StraddleQuote],
    earnings_on: date | None,
    price: float | None,
    as_of: datetime,
    policy: ExpectationsPolicy,
) -> tuple[float | None, str | None]:
    """Expected absolute earnings-day move priced by options.

    An at-the-money straddle costs about the expected absolute move until
    expiry, and its square grows with time. So with ``m`` = straddle / price
    and ``t`` = trading days to expiry, the earnings part is
    ``sqrt(m_after² − m_before² × t_after / t_before)``. Without an expiry
    before earnings, the whole ``m_after`` is returned as an upper bound.
    Returns the move (or None) and a note for the reader.
    """
    if earnings_on is None or price is None or not straddles:
        return None, "No usable options quote around the next earnings date."
    before = [s for s in straddles if s.expiry < earnings_on]
    after = [s for s in straddles if s.expiry > earnings_on]
    if not after:
        return None, "No listed options expire after the next earnings date."
    m_after, reason = _straddle_move(after[0], price, policy)
    if m_after is None:
        return None, reason
    if not before:
        return m_after, (
            "No options expire before earnings, so the implied move also includes "
            "ordinary volatility until expiry; treat it as an upper bound."
        )
    m_before, reason = _straddle_move(before[-1], price, policy)
    if m_before is None:
        return None, reason
    t_before = _trading_days(as_of, before[-1].expiry)
    t_after = _trading_days(as_of, after[0].expiry)
    event = m_after**2 - m_before**2 * t_after / t_before
    if event <= 0:
        return None, ("Options price no earnings-day jump beyond ordinary volatility.")
    return event**0.5, None


def _straddle_move(
    straddle: StraddleQuote, price: float, policy: ExpectationsPolicy
) -> tuple[float | None, str | None]:
    mids = []
    for bid, ask in (
        (straddle.call_bid, straddle.call_ask),
        (straddle.put_bid, straddle.put_ask),
    ):
        if bid <= 0 or ask < bid:
            return None, "Option quotes have no bid or ask (markets may be closed)."
        mid = (bid + ask) / 2
        if (ask - bid) / mid > policy.max_option_spread:
            return None, (
                f"Option quotes for {straddle.expiry} are too wide (bid-ask over "
                f"{policy.max_option_spread:.0%} of the mid); markets may be closed."
            )
        mids.append(mid)
    return sum(mids) / price, None


def _trading_days(as_of: datetime, expiry: date) -> int:
    """Weekdays after the as_of day up to and including expiry (at least 1)."""
    day, count = _day(as_of), 0
    while day < expiry:
        day += timedelta(days=1)
        count += day.weekday() < 5
    return max(count, 1)


def past_earnings_moves(
    filings: list[dict[str, Any]],
    market: PreparedMarketData | None,
    as_of: datetime,
    limit: int,
) -> list[PastEarningsMove]:
    """Close-to-close moves on the trading day that reacted to each release.

    A release accepted before 09:30 ET moves that day's close; a later one
    moves the next trading day's close.
    """
    if market is None or len(market.daily_history) < 2:
        return []
    closes = {bar.day: bar.close for bar in market.daily_history}
    days = sorted(closes)
    moves: list[PastEarningsMove] = []
    releases = [
        row
        for row in filings
        if row.get("form") == "8-K"
        and "2.02" in str(row.get("items", "")).split(",")
        and row.get("acceptanceDateTime")
    ]
    for row in sorted(releases, key=lambda r: r["acceptanceDateTime"], reverse=True):
        released = datetime.fromisoformat(
            row["acceptanceDateTime"].replace("Z", "+00:00")
        ).astimezone(EASTERN)
        if released > as_of:
            continue
        before_open = released.time() < time(9, 30)
        first = released.date() if before_open else released.date() + timedelta(1)
        reaction = next((d for d in days if d >= first), None)
        if reaction is None:
            continue
        index = days.index(reaction)
        # Two releases on one reaction day (e.g. an amended 8-K) count once.
        if index == 0 or any(m.reaction_day == reaction for m in moves):
            continue
        previous = days[index - 1]
        moves.append(
            PastEarningsMove(
                accession=str(row["accessionNumber"]),
                released_at=released,
                reaction_day=reaction,
                move=closes[reaction] / closes[previous] - 1,
            )
        )
        if len(moves) == limit:
            break
    return moves


def _readings(
    *,
    price,
    targets,
    targets_ids,
    path,
    estimates_ids,
    revisions,
    implied,
    implied_reason,
    options_ids,
    past,
    history_ids,
    short,
    short_ids,
    policy,
) -> list[ExpectationReading]:
    def reading(name, value, unit, reason, ids=()):
        return ExpectationReading(
            name=name,
            value=value,
            unit=unit,
            unavailable_reason=None if value is not None else reason,
            evidence_ids=list(ids) if value is not None else [],
        )

    no_targets = "No analyst price target in the window."
    firms = targets.firms if targets else None
    spread = (
        (targets.bull - targets.bear) / targets.median
        if targets and targets.bull is not None and targets.bear is not None
        else None
    )
    eps_year = next((r for r in revisions if r.period == "current_year"), None)
    revision_total = eps_year.up_30_days + eps_year.down_30_days if eps_year else 0
    # Mean absolute move: comparable to a straddle's expected absolute move.
    typical = sum(abs(m.move) for m in past) / len(past) if past else None
    growth = _revenue_readings(path)
    return [
        reading(
            "analyst_median_upside",
            targets.median / price - 1 if targets and price else None,
            "ratio",
            no_targets if not targets else "No reference price.",
            targets_ids,
        ),
        reading(
            "analyst_bull_bear_spread",
            spread,
            "ratio",
            no_targets
            if not targets
            else f"Only {firms} firms published a target; the bull/bear split "
            f"needs {policy.split_min_firms}.",
            targets_ids,
        ),
        reading("analyst_firms", firms, "count", no_targets, targets_ids),
        *growth,
        reading(
            "eps_revision_balance_30_days",
            (eps_year.up_30_days - eps_year.down_30_days) / revision_total
            if eps_year and revision_total
            else None,
            "ratio",
            "No analyst changed a current-year EPS estimate in 30 days."
            if eps_year
            else "No estimate revisions are available.",
            estimates_ids,
        ),
        reading(
            "options_implied_move",
            implied,
            "ratio",
            implied_reason or "No options-implied move.",
            options_ids,
        ),
        reading(
            "typical_earnings_move",
            typical,
            "ratio",
            "No past earnings release with price history.",
            history_ids,
        ),
        reading(
            "implied_vs_typical_move",
            implied / typical if implied is not None and typical else None,
            "multiple",
            "Both the implied and the typical earnings move are needed.",
            [*options_ids, *history_ids],
        ),
        reading(
            "short_share_of_float",
            short.share_of_float if short else None,
            "ratio",
            "Short interest is unavailable.",
            short_ids,
        ),
    ]


def _revenue_readings(path: RevenuePath | None) -> list[ExpectationReading]:
    """Growth readings that always name the fiscal years they compare."""
    points = {(p.source, p.fiscal_year): p for p in path.points} if path else {}
    reported = [p for p in path.points if p.source == "reported"] if path else []
    last = reported[-1] if reported else None
    fy = last.fiscal_year if last else 0
    before = points.get(("reported", fy - 1))
    current = points.get(("consensus", fy + 1))
    mismatch = path.basis_note if path and path.basis == "mismatch" else None
    no_estimate = mismatch or "No current-year revenue estimate."
    last_growth = last.growth if last else None
    current_growth = current.growth if current else None

    def ids(*sources: RevenuePoint | None) -> list[str]:
        return [i for point in sources if point for i in point.evidence_ids]

    def reading(name, value, reason, evidence, period, unit="ratio"):
        return ExpectationReading(
            name=name,
            value=value,
            unit=unit,
            period=period if value is not None else None,
            unavailable_reason=None if value is not None else reason,
            evidence_ids=evidence if value is not None else [],
        )

    return [
        reading(
            "consensus_revenue_growth_current_year",
            current_growth,
            no_estimate,
            ids(current, last),
            f"FY{fy + 1}e vs FY{fy}",
        ),
        reading(
            "reported_revenue_growth_last_year",
            last_growth,
            "Two reported fiscal years of revenue are needed.",
            ids(last, before),
            f"FY{fy} vs FY{fy - 1}",
        ),
        reading(
            "revenue_growth_two_year_average",
            (current.revenue / before.revenue) ** 0.5 - 1
            if current and before and current_growth is not None
            else None,
            mismatch or "Needs two reported years and a current-year estimate.",
            ids(before, current),
            f"FY{fy - 1} to FY{fy + 1}e, per year",
        ),
        reading(
            "revenue_growth_acceleration",
            current_growth - last_growth
            if current_growth is not None and last_growth is not None
            else None,
            no_estimate,
            ids(current, last),
            f"FY{fy + 1}e growth minus FY{fy} growth",
            unit="rate_difference",
        ),
    ]


def _day(moment: datetime) -> date:
    return moment.astimezone(EASTERN).date()
