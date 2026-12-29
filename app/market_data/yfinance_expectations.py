"""yfinance adapter for the expectation views: analysts, options, short interest.

yfinance is an unofficial Yahoo Finance client. Each view is fetched on its
own; a failure or an empty table becomes a gap for that view only.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import yfinance  # type: ignore[import-untyped]

from app.domain.schemas.market_expectations import (
    AnalystEstimate,
    AnalystTargetAction,
    EstimatePeriod,
    EstimateRevisions,
    ExpectationsSnapshot,
    RatingCounts,
    ShortInterest,
    StockSplit,
    StraddleQuote,
)

logger = logging.getLogger(__name__)
_PERIODS: dict[str, EstimatePeriod] = {
    "0q": "current_quarter",
    "+1q": "next_quarter",
    "0y": "current_year",
    "+1y": "next_year",
}


class YFinanceExpectationsProvider:
    name = "yfinance"

    def __init__(
        self,
        ticker_factory: Callable[[str], Any] = yfinance.Ticker,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._ticker_factory = ticker_factory
        self._clock = clock

    async def snapshot(
        self,
        asset: str,
        *,
        earnings_after: date | None,
        reference_price: float | None,
    ) -> ExpectationsSnapshot:
        return await asyncio.to_thread(
            self._snapshot, asset.upper(), earnings_after, reference_price
        )

    def _snapshot(
        self, symbol: str, earnings_after: date | None, price: float | None
    ) -> ExpectationsSnapshot:
        ticker = self._ticker_factory(symbol)
        observed_at = self._clock()
        gaps: list[str] = []

        def view(label: str, fetch: Callable[[], Any]) -> Any:
            try:
                return fetch()
            except Exception:
                logger.warning(
                    "yfinance_expectations.%s.failed asset=%s", label, symbol
                )
                gaps.append(f"{label} is unavailable from the provider.")
                return None

        targets = view("Analyst target history", lambda: _targets(ticker))
        estimates = view("Analyst estimates", lambda: _estimates(ticker))
        revisions = view("Estimate revisions", lambda: _revisions(ticker))
        ratings = view("Analyst ratings", lambda: _ratings(ticker))
        short = view("Short interest", lambda: _short_interest(ticker))
        splits = view("Stock split history", lambda: _splits(ticker))
        straddles: list[StraddleQuote] = []
        if earnings_after is None:
            gaps.append("No upcoming earnings date, so no options-implied move.")
        elif price is None:
            gaps.append("No reference price, so no at-the-money options.")
        else:
            straddles = (
                view(
                    "Options chain",
                    lambda: _straddles(
                        ticker, earnings_after, price, observed_at, gaps
                    ),
                )
                or []
            )
        return ExpectationsSnapshot(
            provider=self.name,
            observed_at=observed_at,
            target_actions=targets or [],
            estimates=estimates or [],
            revisions=revisions or [],
            ratings=ratings,
            earnings_on=earnings_after,
            straddles=straddles,
            short_interest=short,
            splits=splits or [],
            gaps=gaps,
        )


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def _aware(value: Any) -> datetime:
    moment = value.to_pydatetime() if hasattr(value, "to_pydatetime") else value
    # Yahoo grade timestamps come without a zone; they are UTC.
    return moment if moment.utcoffset() is not None else moment.replace(tzinfo=UTC)


def _targets(ticker: Any) -> list[AnalystTargetAction]:
    frame = ticker.upgrades_downgrades
    actions: list[AnalystTargetAction] = []
    if frame is None:
        return actions
    for index, row in frame.iterrows():
        target = _number(row.get("currentPriceTarget"))
        firm = str(row.get("Firm") or "").strip()
        if target is None or target <= 0 or not firm:
            continue
        prior = _number(row.get("priorPriceTarget"))
        rating = str(row.get("ToGrade") or "").strip() or None
        actions.append(
            AnalystTargetAction(
                firm=firm,
                announced_at=_aware(index),
                price_target=target,
                prior_price_target=prior if prior and prior > 0 else None,
                rating=rating,
            )
        )
    return sorted(actions, key=lambda action: action.announced_at)


def _estimates(ticker: Any) -> list[AnalystEstimate]:
    rows: list[AnalystEstimate] = []
    for metric, frame, year_ago in (
        ("revenue", ticker.revenue_estimate, "yearAgoRevenue"),
        ("eps", ticker.earnings_estimate, "yearAgoEps"),
    ):
        if frame is None:
            continue
        for key, period in _PERIODS.items():
            if key not in frame.index:
                continue
            row = frame.loc[key]
            values = [_number(row.get(c)) for c in ("avg", "low", "high")]
            analysts = _number(row.get("numberOfAnalysts"))
            if None in values or not analysts:
                continue
            rows.append(
                AnalystEstimate(
                    period=period,
                    metric=metric,
                    average=values[0],
                    low=values[1],
                    high=values[2],
                    analysts=int(analysts),
                    year_ago=_number(row.get(year_ago)),
                )
            )
    return rows


def _revisions(ticker: Any) -> list[EstimateRevisions]:
    frame = ticker.eps_revisions
    rows: list[EstimateRevisions] = []
    if frame is None:
        return rows
    for key, period in _PERIODS.items():
        if key not in frame.index:
            continue
        row = frame.loc[key]
        counts = [
            _number(row.get(c))
            for c in ("upLast7days", "upLast30days", "downLast7Days", "downLast30days")
        ]
        if None in counts:
            continue
        rows.append(
            EstimateRevisions(
                period=period,
                up_7_days=int(counts[0]),
                up_30_days=int(counts[1]),
                down_7_days=int(counts[2]),
                down_30_days=int(counts[3]),
            )
        )
    return rows


def _ratings(ticker: Any) -> RatingCounts | None:
    frame = ticker.recommendations_summary
    if frame is None or len(frame) == 0:
        return None
    current = frame[frame["period"] == "0m"]
    if len(current) == 0:
        return None
    row = current.iloc[0]
    counts = {
        name: int(_number(row.get(column)) or 0)
        for name, column in (
            ("strong_buy", "strongBuy"),
            ("buy", "buy"),
            ("hold", "hold"),
            ("sell", "sell"),
            ("strong_sell", "strongSell"),
        )
    }
    return RatingCounts(**counts) if sum(counts.values()) else None


def _splits(ticker: Any) -> list[StockSplit]:
    series = ticker.splits
    if series is None:
        return []
    splits = []
    for moment, ratio in series.items():
        value = _number(ratio)
        if value and value > 0 and value != 1:
            day = moment.date() if hasattr(moment, "date") else moment
            splits.append(StockSplit(day=day, ratio=value))
    return sorted(splits, key=lambda split: split.day)


def _short_interest(ticker: Any) -> ShortInterest | None:
    info = ticker.info or {}
    share = _number(info.get("shortPercentOfFloat"))
    if share is None or not 0 <= share <= 1:
        return None
    reported = _number(info.get("dateShortInterest"))
    return ShortInterest(
        share_of_float=share,
        days_to_cover=_number(info.get("shortRatio")),
        reported_on=datetime.fromtimestamp(reported, UTC).date() if reported else None,
    )


def _straddles(
    ticker: Any, earnings_on: date, price: float, now: datetime, gaps: list[str]
) -> list[StraddleQuote]:
    """The last expiry before earnings and the first one after it.

    An expiry on the earnings day itself is skipped: the release may come
    after that day's close. If either chosen expiry has no two-sided
    at-the-money quote, none is returned: one alone would mislead.
    """
    today = now.date()
    expiries = sorted(date.fromisoformat(e) for e in ticker.options or [])
    before = [e for e in expiries if today < e < earnings_on]
    after = [e for e in expiries if e > earnings_on]
    chosen = ([before[-1]] if before else []) + ([after[0]] if after else [])
    quotes = [_atm_straddle(ticker, expiry, price) for expiry in chosen]
    missing = [e for e, q in zip(chosen, quotes, strict=True) if q is None]
    if missing:
        gaps.append(f"No two-sided at-the-money option quote for {missing[0]}.")
        return []
    return [quote for quote in quotes if quote is not None]


def _atm_straddle(ticker: Any, expiry: date, price: float) -> StraddleQuote | None:
    chain = ticker.option_chain(expiry.isoformat())

    def quoted(frame: Any) -> dict[float, tuple[float, float]]:
        rows = {}
        for _, row in frame.iterrows():
            strike = _number(row.get("strike"))
            bid, ask = _number(row.get("bid")), _number(row.get("ask"))
            if strike and bid and ask and 0 < bid <= ask:
                rows[strike] = (bid, ask)
        return rows

    calls, puts = quoted(chain.calls), quoted(chain.puts)
    strikes = [strike for strike in calls if strike in puts]
    if not strikes:
        return None
    strike = min(strikes, key=lambda s: abs(s - price))
    return StraddleQuote(
        expiry=expiry,
        strike=strike,
        call_bid=calls[strike][0],
        call_ask=calls[strike][1],
        put_bid=puts[strike][0],
        put_ask=puts[strike][1],
    )
