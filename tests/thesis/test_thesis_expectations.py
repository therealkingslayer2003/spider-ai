"""R1: the multi-view expectations baseline (analysts, options, short sellers)."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from app.domain.schemas.asset_thesis import MarketPriceEvidence
from app.domain.schemas.market_expectations import (
    AnalystEstimate,
    AnalystTargetAction,
    EstimateRevisions,
    ExpectationsSnapshot,
    RatingCounts,
    ShortInterest,
    StockSplit,
    StraddleQuote,
)
from app.domain.schemas.thesis_data import MarketQuote, PreparedMarketData, PriceBar
from app.infrastructure.db.database import Database
from app.infrastructure.db.source_data_repository import SourceDataRepository
from app.market_data.yfinance_expectations import YFinanceExpectationsProvider
from app.workflows.asset_thesis.data_preparation.expectations import (
    ExpectationsPolicy,
    build_expectations,
    implied_move,
    past_earnings_moves,
    revenue_path,
    split_adjusted,
    summarize_targets,
)
from app.workflows.asset_thesis.data_preparation.tools import ExpectationsTool
from tests.thesis.test_thesis_data_preparation import _rich_financials

AS_OF = datetime(2026, 12, 14, 22, 0, tzinfo=UTC)  # 17:00 ET, after the close
POLICY = ExpectationsPolicy(
    target_window_days=365,
    split_min_firms=8,
    max_option_spread=0.25,
    earnings_moves=8,
    revenue_base_tolerance=0.01,
)


def _action(firm: str, target: float, days_ago: int) -> AnalystTargetAction:
    return AnalystTargetAction(
        firm=firm, announced_at=AS_OF - timedelta(days=days_ago), price_target=target
    )


EARNINGS = date(2027, 1, 28)  # Thursday


def _straddle(
    call=(5.9, 6.1), put=(5.9, 6.1), expiry=date(2027, 1, 29)
) -> StraddleQuote:
    return StraddleQuote(
        expiry=expiry,
        strike=100.0,
        call_bid=call[0],
        call_ask=call[1],
        put_bid=put[0],
        put_ask=put[1],
    )


def _market(price: float = 100.0) -> PreparedMarketData:
    start = date(2026, 1, 2)
    bars = [
        PriceBar(day=start + timedelta(days=i), close=100.0)
        for i in range(0, 346)
        if (start + timedelta(days=i)).weekday() < 5
    ]
    # Earnings reactions: +6% on 2026-04-30, -4% on 2026-07-31.
    for day, close in ((date(2026, 4, 30), 106.0), (date(2026, 7, 31), 96.0)):
        bars = [PriceBar(day=b.day, close=close) if b.day == day else b for b in bars]
    evidence = MarketPriceEvidence(
        evidence_id="price:fake:EX",
        url="https://example.test",
        retrieved_at=AS_OF,
        provider="fake",
        price_as_of=AS_OF,
    )
    return PreparedMarketData(
        provider="fake",
        quote=MarketQuote(
            price=price, price_as_of=AS_OF, basis="daily_close", evidence=evidence
        ),
        daily_history=bars,
        history_evidence=evidence.model_copy(update={"evidence_id": "history:fake"}),
    )


FILINGS = [
    # Before the open: the same day reacts.
    {
        "form": "8-K",
        "items": "2.02,9.01",
        "accessionNumber": "q1",
        "acceptanceDateTime": "2026-04-30T11:00:00.000Z",
    },
    # After the close: the next trading day (Friday 31 Jul) reacts.
    {
        "form": "8-K",
        "items": "2.02",
        "accessionNumber": "q2",
        "acceptanceDateTime": "2026-07-30T21:00:00.000Z",
    },
    # A second release for the same reaction day counts once.
    {
        "form": "8-K",
        "items": "2.02",
        "accessionNumber": "q1-repeat",
        "acceptanceDateTime": "2026-04-30T10:00:00.000Z",
    },
    {
        "form": "8-K",
        "items": "5.07",
        "accessionNumber": "vote",
        "acceptanceDateTime": "2026-06-01T12:00:00.000Z",
    },
    {
        "form": "8-K",
        "items": "2.02",
        "accessionNumber": "future",
        "acceptanceDateTime": "2027-01-30T12:00:00.000Z",
    },
]


def _snapshot(observed_at: datetime = AS_OF, firms: int = 10) -> ExpectationsSnapshot:
    return ExpectationsSnapshot(
        provider="yfinance",
        observed_at=observed_at,
        target_actions=[
            *(_action(f"Firm {i}", 90.0 + 5 * i, 30) for i in range(firms)),
            _action("Firm 0", 70.0, 200),  # superseded by its newer target
            _action("Old Firm", 500.0, 400),  # outside the 365-day window
        ],
        estimates=[
            AnalystEstimate(
                period="current_year",
                metric="revenue",
                average=132.0,
                low=128.0,
                high=135.0,
                analysts=12,
                year_ago=120.0,
            )
        ],
        revisions=[
            EstimateRevisions(
                period="current_year",
                up_7_days=1,
                up_30_days=6,
                down_7_days=0,
                down_30_days=2,
            )
        ],
        ratings=RatingCounts(strong_buy=2, buy=6, hold=2, sell=0, strong_sell=0),
        earnings_on=EARNINGS,
        straddles=[_before(), _straddle()],
        short_interest=ShortInterest(share_of_float=0.05, days_to_cover=2.5),
    )


def test_targets_keep_each_firms_latest_and_split_only_with_enough_firms():
    summary = summarize_targets(_snapshot().target_actions, AS_OF, POLICY)
    assert summary.firms == 10
    assert {a.firm for a in summary.latest_by_firm} >= {"Firm 0"}
    assert "Old Firm" not in {a.firm for a in summary.latest_by_firm}
    assert summary.low == 90.0 and summary.high == 135.0
    assert summary.median == pytest.approx(112.5)
    assert summary.bear < summary.median < summary.bull

    few = summarize_targets(_snapshot(firms=5).target_actions, AS_OF, POLICY)
    assert few.firms == 5 and few.bear is None and few.bull is None
    # A target announced after as_of is never seen.
    assert summarize_targets([_action("Late", 100.0, -1)], AS_OF, POLICY) is None


def _before() -> StraddleQuote:
    return _straddle(call=(4.9, 5.1), put=(4.9, 5.1), expiry=date(2027, 1, 22))


def _move(straddles):
    return implied_move(straddles, EARNINGS, 100.0, AS_OF, POLICY)


def test_implied_move_removes_ordinary_volatility_with_the_earlier_expiry():
    # 29 trading days to 22 Jan, 34 to 29 Jan; straddles cost 10% and 12%.
    move, note = _move([_before(), _straddle()])
    assert move == pytest.approx((0.12**2 - 0.10**2 * 34 / 29) ** 0.5)
    assert note is None
    upper, note = _move([_straddle()])
    assert upper == pytest.approx(0.12) and "upper bound" in note
    flat, note = _move([_before(), _straddle(call=(5.0, 5.2), put=(5.0, 5.2))])
    assert flat is None and "no earnings-day jump" in note


def test_implied_move_needs_tight_two_sided_quotes():
    assert _move([_before(), _straddle(call=(0.0, 10.0))])[0] is None
    wide, why = _move([_before(), _straddle(call=(2.0, 10.0))])
    assert wide is None and "too wide" in why
    assert _move([_before()])[0] is None  # nothing expires after earnings


def test_past_earnings_moves_use_the_reaction_day_of_each_release():
    moves = past_earnings_moves(FILINGS, _market(), AS_OF, limit=8)
    assert [m.accession for m in moves] == ["q2", "q1"]
    assert moves[0].reaction_day == date(2026, 7, 31)
    assert moves[0].move == pytest.approx(96 / 100 - 1)
    assert moves[1].reaction_day == date(2026, 4, 30)
    assert moves[1].move == pytest.approx(0.06)


def test_same_day_snapshot_yields_every_reading_with_evidence():
    result = build_expectations(
        asset="EX",
        as_of=AS_OF,
        snapshot=_snapshot(),
        filings=FILINGS,
        market=_market(),
        financials=_rich_financials(),
        policy=POLICY,
    )
    readings = {r.name: r for r in result.readings}
    assert readings["analyst_median_upside"].value == pytest.approx(0.125)
    assert readings["consensus_revenue_growth_current_year"].value == pytest.approx(0.1)
    assert readings["reported_revenue_growth_last_year"].value == pytest.approx(
        120 / 111 - 1
    )
    assert readings["eps_revision_balance_30_days"].value == pytest.approx(0.5)
    implied = (0.12**2 - 0.10**2 * 34 / 29) ** 0.5
    assert readings["options_implied_move"].value == pytest.approx(implied)
    assert readings["typical_earnings_move"].value == pytest.approx(0.05)
    assert readings["implied_vs_typical_move"].value == pytest.approx(implied / 0.05)
    assert readings["short_share_of_float"].value == 0.05
    assert all(r.evidence_ids for r in result.readings if r.value is not None)
    views = {e.view for e in result.evidence}
    assert views == {
        "analyst_targets",
        "analyst_estimates",
        "analyst_ratings",
        "options_implied_move",
        "short_interest",
    }


def test_a_past_as_of_keeps_target_history_but_drops_snapshot_only_views():
    later = _snapshot(observed_at=AS_OF + timedelta(days=20))
    result = build_expectations(
        asset="EX",
        as_of=AS_OF,
        snapshot=later,
        filings=FILINGS,
        market=_market(),
        financials=None,
        policy=POLICY,
    )
    readings = {r.name: r for r in result.readings}
    assert result.targets is not None and result.estimates == []
    assert readings["options_implied_move"].value is None
    assert readings["short_share_of_float"].unavailable_reason
    assert any("no history" in gap for gap in result.gaps)


def test_thin_coverage_and_missing_snapshot_explain_themselves():
    thin = build_expectations(
        asset="EX",
        as_of=AS_OF,
        snapshot=_snapshot(firms=3),
        filings=[],
        market=_market(),
        financials=None,
        policy=POLICY,
    )
    spread = next(r for r in thin.readings if r.name == "analyst_bull_bear_spread")
    assert spread.value is None and "needs 8" in spread.unavailable_reason

    none = build_expectations(
        asset="EX",
        as_of=AS_OF,
        snapshot=None,
        filings=[],
        market=None,
        financials=None,
        policy=POLICY,
    )
    assert all(r.value is None and r.unavailable_reason for r in none.readings)


class _Ticker:
    upgrades_downgrades = pd.DataFrame(
        {
            "Firm": ["A", "B"],
            "ToGrade": ["Buy", "Hold"],
            "currentPriceTarget": [110.0, 0.0],
            "priorPriceTarget": [100.0, 0.0],
        },
        index=pd.to_datetime(["2026-12-01 14:00", "2026-11-01 10:00"]),
    )
    revenue_estimate = pd.DataFrame(
        {
            "avg": [30.0],
            "low": [29.0],
            "high": [31.0],
            "numberOfAnalysts": [10],
            "yearAgoRevenue": [27.0],
        },
        index=["0q"],
    )
    earnings_estimate = None
    eps_revisions = pd.DataFrame(
        {
            "upLast7days": [1],
            "upLast30days": [3],
            "downLast7Days": [0],
            "downLast30days": [1],
        },
        index=["0y"],
    )
    recommendations_summary = pd.DataFrame(
        {
            "period": ["0m"],
            "strongBuy": [1],
            "buy": [2],
            "hold": [3],
            "sell": [0],
            "strongSell": [0],
        }
    )
    info = {"shortPercentOfFloat": 0.04, "shortRatio": 1.5}
    splits = pd.Series(
        [10.0, 1.0], index=pd.to_datetime(["2024-06-10 09:30", "2025-01-02 09:30"])
    )
    options = ("2026-12-18", "2027-01-15")

    def option_chain(self, expiry):
        frame = pd.DataFrame(
            {"strike": [95.0, 99.0, 100.0], "bid": [7, 0, 4], "ask": [8, 6, 5]}
        )
        return SimpleNamespace(calls=frame, puts=frame)


async def test_provider_normalizes_each_view_and_picks_the_expiry_after_earnings():
    provider = YFinanceExpectationsProvider(
        ticker_factory=lambda _: _Ticker(), clock=lambda: AS_OF
    )
    snapshot = await provider.snapshot(
        "ex", earnings_after=date(2027, 1, 10), reference_price=99.0
    )
    assert [a.firm for a in snapshot.target_actions] == ["A"]
    assert snapshot.target_actions[0].announced_at.tzinfo is not None
    assert snapshot.estimates[0].period == "current_quarter"
    assert snapshot.revisions[0].up_30_days == 3
    assert snapshot.ratings.hold == 3
    assert snapshot.short_interest.share_of_float == 0.04
    assert snapshot.splits == [StockSplit(day=date(2024, 6, 10), ratio=10.0)]
    assert [q.expiry for q in snapshot.straddles] == [
        date(2026, 12, 18),
        date(2027, 1, 15),
    ]
    # 99 is nearest to the price but has no bid, so 100 is used.
    assert {q.strike for q in snapshot.straddles} == {100.0}

    no_date = await provider.snapshot("ex", earnings_after=None, reference_price=99.0)
    assert no_date.straddles == [] and any("earnings" in g for g in no_date.gaps)

    class _NoBids(_Ticker):
        def option_chain(self, expiry):
            frame = pd.DataFrame({"strike": [100.0], "bid": [0.0], "ask": [1.0]})
            return SimpleNamespace(calls=frame, puts=frame)

    blank = await YFinanceExpectationsProvider(
        ticker_factory=lambda _: _NoBids(), clock=lambda: AS_OF
    ).snapshot("ex", earnings_after=date(2027, 1, 10), reference_price=99.0)
    assert blank.straddles == []
    assert any("2026-12-18" in gap for gap in blank.gaps)


class _Repository:
    def __init__(self) -> None:
        self.records = []

    async def newest(self, **_):
        return list(reversed(self.records))

    async def append(self, record) -> None:
        self.records.append(record)


class _Provider:
    name = "yfinance"

    def __init__(self) -> None:
        self.calls = 0

    async def snapshot(self, asset, *, earnings_after, reference_price):
        self.calls += 1
        return _snapshot(observed_at=AS_OF)


async def test_tool_reuses_a_fresh_snapshot_and_appends_a_new_one_otherwise():
    repository, provider = _Repository(), _Provider()
    tool = ExpectationsTool(
        provider,  # type: ignore[arg-type]
        repository,  # type: ignore[arg-type]
        policy=POLICY,
        max_age=timedelta(minutes=60),
        clock=lambda: AS_OF,
    )
    kwargs = dict(asset="EX", filings=FILINGS, market=_market(), financials=None)
    first = await tool.prepare(as_of=AS_OF, **kwargs)
    again = await tool.prepare(as_of=AS_OF + timedelta(minutes=30), **kwargs)
    assert provider.calls == 1 and len(repository.records) == 1
    assert first.targets.firms == again.targets.firms == 10
    # A past date reuses the stored snapshot for its target history.
    past = await tool.prepare(as_of=AS_OF - timedelta(days=60), **kwargs)
    assert provider.calls == 1 and past.estimates == []


async def test_replay_finds_its_snapshot_behind_later_ones(tmp_path):
    database = Database(tmp_path / "source.db")
    repository = SourceDataRepository(database)

    class _Daily(_Provider):
        async def snapshot(self, asset, *, earnings_after, reference_price):
            self.calls += 1
            return _snapshot(observed_at=self.at)

    provider = _Daily()
    kwargs = dict(asset="EX", filings=FILINGS, market=_market(), financials=None)
    # The frozen run, then a week of daily snapshots stored after it.
    for days in range(8):
        provider.at = AS_OF + timedelta(days=days)
        await ExpectationsTool(
            provider,  # type: ignore[arg-type]
            repository,  # type: ignore[arg-type]
            policy=POLICY,
            max_age=timedelta(minutes=60),
            clock=lambda at=provider.at: at,
        ).prepare(as_of=provider.at, **kwargs)
    assert provider.calls == 8

    replay = await ExpectationsTool(
        provider,  # type: ignore[arg-type]
        repository,  # type: ignore[arg-type]
        policy=POLICY,
        max_age=timedelta(minutes=60),
        clock=lambda: AS_OF + timedelta(days=30),
    ).prepare(as_of=AS_OF, **kwargs)
    assert provider.calls == 8
    assert replay.observed_at == AS_OF and replay.estimates
    await database.close()


def test_targets_before_a_split_are_converted_to_current_share_units():
    before = AnalystTargetAction(
        firm="A",
        announced_at=datetime(2024, 5, 20, 14, tzinfo=UTC),
        price_target=1100.0,
        prior_price_target=1000.0,
    )
    after = AnalystTargetAction(
        firm="B", announced_at=datetime(2024, 7, 1, 14, tzinfo=UTC), price_target=140.0
    )
    split = StockSplit(day=date(2024, 6, 10), ratio=10.0)
    adjusted = split_adjusted([before, after], [split])
    assert adjusted[0].price_target == pytest.approx(110.0)
    assert adjusted[0].prior_price_target == pytest.approx(100.0)
    assert adjusted[1] is after


def _revenue(average: float, year_ago: float | None, period="current_year"):
    return AnalystEstimate(
        period=period,
        metric="revenue",
        average=average,
        low=average * 0.95,
        high=average * 1.05,
        analysts=10,
        year_ago=year_ago,
    )


def test_revenue_path_puts_estimates_on_the_reported_fiscal_calendar():
    # Reported FY2023 100, FY2024 111, FY2025 120; analysts' base is FY2025.
    estimates = [_revenue(132.0, 120.0), _revenue(145.2, 132.0, "next_year")]
    path = revenue_path(estimates, _rich_financials(), POLICY, ["x"])
    assert path.basis == "matched"
    assert [(p.fiscal_year, p.source) for p in path.points] == [
        (2023, "reported"),
        (2024, "reported"),
        (2025, "reported"),
        (2026, "consensus"),
        (2027, "consensus"),
    ]
    assert path.points[3].growth == pytest.approx(0.1)
    assert path.points[4].growth == pytest.approx(0.1)

    result = build_expectations(
        asset="EX",
        as_of=AS_OF,
        snapshot=_snapshot().model_copy(update={"estimates": estimates}),
        filings=[],
        market=_market(),
        financials=_rich_financials(),
        policy=POLICY,
    )
    readings = {r.name: r for r in result.readings}
    two_year = readings["revenue_growth_two_year_average"]
    assert two_year.value == pytest.approx((132 / 111) ** 0.5 - 1)
    assert two_year.period == "FY2024 to FY2026e, per year"
    acceleration = readings["revenue_growth_acceleration"]
    assert acceleration.value == pytest.approx(0.1 - (120 / 111 - 1))
    assert acceleration.unit == "rate_difference"
    assert readings["consensus_revenue_growth_current_year"].period == (
        "FY2026e vs FY2025"
    )


def test_revenue_path_refuses_growth_across_different_bases():
    estimates = [_revenue(95.0, 90.0), _revenue(99.0, 95.0, "next_year")]
    path = revenue_path(estimates, _rich_financials(), POLICY, ["x"])
    assert path.basis == "mismatch" and "matches no reported" in path.basis_note
    assert path.points[3].growth is None
    assert path.points[4].growth == pytest.approx(99 / 95 - 1)

    stale = revenue_path([_revenue(120.0, 111.0)], _rich_financials(), POLICY, [])
    assert stale.basis == "mismatch" and "stale" in stale.basis_note

    result = build_expectations(
        asset="EX",
        as_of=AS_OF,
        snapshot=_snapshot().model_copy(update={"estimates": estimates}),
        filings=[],
        market=_market(),
        financials=_rich_financials(),
        policy=POLICY,
    )
    readings = {r.name: r for r in result.readings}
    for name in (
        "consensus_revenue_growth_current_year",
        "revenue_growth_two_year_average",
        "revenue_growth_acceleration",
    ):
        assert readings[name].value is None
        assert "matches no reported" in readings[name].unavailable_reason
    assert readings["reported_revenue_growth_last_year"].value is not None
    assert any("matches no reported" in gap for gap in result.gaps)
