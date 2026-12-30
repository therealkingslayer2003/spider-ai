"""Has the price, and the analyst consensus, caught up with recent events?

Recent material events (catalysts disclosed in the lookback, and the latest
earnings release) form one window starting at the earliest of them; a price
move cannot be attributed to one event within a window.

- reaction = (stock return − benchmark return since the close before the
  window) ÷ (typical daily market-adjusted move × √trading days)
- firms updated = share of covering firms with a new price target since the
  window started

Labels: priced_in (reacted, most firms updated), catching_up (reacted, most
firms not yet), mixed (no clear net move, but material events point both
ways), no_reaction, no_recent_events, unknown (not enough price history).
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import pstdev

from app.domain.schemas.asset_thesis import ConsensusFreshness, ThesisCatalyst
from app.domain.schemas.thesis_data import PriceBar
from app.workflows.asset_thesis.data_preparation.freshness import EASTERN
from app.workflows.asset_thesis.state import PreparedThesisData

SCHEDULED_EARNINGS_TITLE = "Next scheduled earnings report"


@dataclass(frozen=True)
class FreshnessPolicy:
    lookback_days: int
    min_reaction: float
    caught_up_share: float
    volatility_days: int

    def __post_init__(self) -> None:
        if self.lookback_days <= 0 or self.volatility_days < 20:
            raise ValueError("Freshness needs a lookback and 20+ volatility days.")
        if self.min_reaction <= 0 or not 0 < self.caught_up_share <= 1:
            raise ValueError("Freshness thresholds are out of range.")


def consensus_freshness(
    prepared: PreparedThesisData,
    catalysts: list[ThesisCatalyst],
    as_of: datetime,
    policy: FreshnessPolicy,
) -> ConsensusFreshness:
    today = as_of.astimezone(EASTERN).date()
    start = today - timedelta(days=policy.lookback_days)
    events: list[tuple[date, str, str, list[str]]] = []
    for catalyst in catalysts:
        if (
            catalyst.title != SCHEDULED_EARNINGS_TITLE
            and catalyst.exposure.materiality != "immaterial"
            and start <= catalyst.disclosed_on <= today
        ):
            events.append(
                (
                    catalyst.disclosed_on,
                    catalyst.title,
                    catalyst.direction,
                    list(catalyst.evidence_ids),
                )
            )
    expectations = prepared.expectations
    release = (
        expectations.past_earnings_moves[0]
        if expectations and expectations.past_earnings_moves
        else None
    )
    if release is not None and start <= release.reaction_day <= today:
        events.append((release.reaction_day, "Latest earnings release", "unclear", []))
    if not events:
        return ConsensusFreshness(
            label="no_recent_events",
            explanation=(
                f"No material event in the last {policy.lookback_days} days; the "
                "consensus reflects what has been disclosed."
            ),
        )
    window = min(day for day, *_ in events)
    names = [title for _, title, *_ in sorted(events)]
    market = prepared.market_data
    history_ids = (
        [market.history_evidence.evidence_id]
        if market is not None and market.history_evidence is not None
        else []
    )
    move = _market_adjusted_move(prepared, window, policy)
    share = _firms_updated(prepared, window)
    base = {
        "window_start": window,
        "events": names,
        "firms_updated_share": share,
    }
    if move is None:
        return ConsensusFreshness(
            label="unknown",
            explanation="Not enough price history to measure the reaction.",
            **base,
        )
    abnormal, reaction = move
    directions = {d for _, _, d, _ in events if d in ("positive", "negative")}
    common = {
        **base,
        "abnormal_move": abnormal,
        "reaction": reaction,
        "evidence_ids": history_ids,
    }
    if abs(reaction) >= policy.min_reaction:
        if share is not None and share >= policy.caught_up_share:
            return ConsensusFreshness(
                label="priced_in",
                explanation=(
                    f"The price moved {abnormal:+.1%} against the market since "
                    f"{window}, and {share:.0%} of covering firms have published "
                    "a new target since; the consensus looks current."
                ),
                **common,
            )
        return ConsensusFreshness(
            label="catching_up",
            explanation=(
                f"The price moved {abnormal:+.1%} against the market since "
                f"{window}, but "
                + (f"only {share:.0%} of" if share is not None else "no")
                + " covering firms have published a new target since; the "
                "consensus may not reflect these events yet."
            ),
            **common,
        )
    if directions == {"positive", "negative"}:
        return ConsensusFreshness(
            label="mixed",
            explanation=(
                f"Events since {window} point in both directions and the net price "
                f"move is small ({abnormal:+.1%} against the market); their "
                "effects cannot be separated."
            ),
            **common,
        )
    return ConsensusFreshness(
        label="no_reaction",
        explanation=(
            f"The price moved only {abnormal:+.1%} against the market since "
            f"{window}, within its normal range."
        ),
        **common,
    )


def _market_adjusted_move(
    prepared: PreparedThesisData, window: date, policy: FreshnessPolicy
) -> tuple[float, float] | None:
    market = prepared.market_data
    if market is None or not market.daily_history:
        return None
    stock = _closes(market.daily_history)
    benchmark = _closes(market.benchmark_history)
    days = sorted(stock)
    before = [d for d in days if d < window]
    after = [d for d in days if d >= window]
    if not before or not after:
        return None
    base_day, last_day = before[-1], after[-1]
    trading_days = len(after)

    def adjusted(start: date, end: date) -> float | None:
        stock_return = stock[end] / stock[start] - 1
        if start in benchmark and end in benchmark:
            return stock_return - (benchmark[end] / benchmark[start] - 1)
        return None if benchmark else stock_return

    abnormal = adjusted(base_day, last_day)
    history = before[-(policy.volatility_days + 1) :]
    daily = [
        value
        for a, b in zip(history, history[1:], strict=False)
        if (value := adjusted(a, b)) is not None
    ]
    if abnormal is None or len(daily) < 20:
        return None
    typical = pstdev(daily)
    if typical == 0:
        return None
    return abnormal, abnormal / (typical * trading_days**0.5)


def _closes(bars: list[PriceBar]) -> dict[date, float]:
    return {bar.day: bar.close for bar in bars}


def _firms_updated(prepared: PreparedThesisData, window: date) -> float | None:
    expectations = prepared.expectations
    targets = expectations.targets if expectations else None
    if targets is None:
        return None
    updated = sum(
        1
        for action in targets.latest_by_firm
        if action.announced_at.astimezone(EASTERN).date() >= window
    )
    return updated / targets.firms
