"""Backtest leakage checks: a past date must see only what existed then."""

import json
from datetime import UTC, date, datetime, timedelta

from app.domain.schemas.thesis_data import PriceBar, SecEntity
from backtest.point_in_time import build_case, split_factor_after
from backtest.run import value_case
from backtest.sources import IssuerSource, PriceSource, SourceStore
from tests.test_thesis_data_preparation import (
    CIK,
    K24,
    K25,
    K26,
    Q26,
    _company_facts,
    _row,
)
from tests.test_thesis_valuation import _policy

FETCHED = datetime(2026, 12, 1, tzinfo=UTC)


def _filing(accession: str, form: str, filed: str, accepted: str) -> dict:
    return {
        "accessionNumber": accession,
        "form": form,
        "filingDate": filed,
        "acceptanceDateTime": accepted,
    }


FILINGS = [
    _filing(K24, "10-K", "2024-02-01", "2024-02-01T16:00:00.000Z"),
    _filing(K25, "10-K", "2025-02-01", "2025-02-01T16:00:00.000Z"),
    _filing(K26, "10-K", "2026-02-01", "2026-02-01T16:00:00.000Z"),
    _filing(Q26, "10-Q", "2026-05-01", "2026-05-01T16:00:00.000Z"),
]


def _issuer(filings=FILINGS, facts=None) -> IssuerSource:
    return IssuerSource(
        entity=SecEntity(cik=CIK, name="Example Corp", sic="7372"),
        filings=filings,
        company_facts=facts or _company_facts(),
        fetched_at=FETCHED,
    )


def _prices(splits=()) -> PriceSource:
    start = date(2024, 1, 1)
    bars = [
        PriceBar(day=start + timedelta(days=i), close=10.0 + i / 100)
        for i in range(0, 1000)
        if (start + timedelta(days=i)).weekday() < 5
    ]
    return PriceSource(bars=bars, splits=list(splits), fetched_at=FETCHED)


def test_a_later_restatement_does_not_reach_an_earlier_date():
    # Before K26 (filed 2026-02-01) the 2024 revenue is the original 110;
    # after it, the restated 111.
    before = build_case("EX", _issuer(), _prices(), date(2025, 6, 2))
    after = build_case("EX", _issuer(), _prices(), date(2026, 6, 1))

    def revenue_2024(case):
        return next(
            item.value
            for item in case.prepared.financials.annual
            if item.metric == "revenue" and item.period_end == date(2024, 12, 31)
        )

    assert revenue_2024(before) == 110.0
    assert revenue_2024(after) == 111.0
    assert before.prepared.financials.fiscal_year_ends[0] == date(2024, 12, 31)


def test_a_filing_accepted_after_the_evening_cutoff_is_not_seen():
    # Q26 accepted at 23:30 UTC (19:30 ET), after the 18:00 ET as_of that day.
    late_q = [
        *FILINGS[:3],
        _filing(Q26, "10-Q", "2026-05-01", "2026-05-01T23:30:00.000Z"),
    ]
    same_day = build_case("EX", _issuer(late_q), _prices(), date(2026, 5, 1))
    next_day = build_case("EX", _issuer(late_q), _prices(), date(2026, 5, 4))
    assert same_day.prepared.financials.latest_periodic_accession == K26
    assert next_day.prepared.financials.latest_periodic_accession == Q26


def test_prices_are_put_back_on_the_share_basis_of_the_date():
    splits = [(date(2025, 3, 3), 2.0), (date(2026, 3, 2), 5.0)]
    assert split_factor_after(splits, date(2025, 1, 2)) == 10.0
    assert split_factor_after(splits, date(2025, 6, 2)) == 5.0
    assert split_factor_after(splits, date(2026, 6, 1)) == 1.0

    adjusted = _prices(splits)
    case = build_case("EX", _issuer(), adjusted, date(2025, 6, 2))
    today_basis = next(b.close for b in adjusted.bars if b.day == date(2025, 6, 2))
    assert case.split_factor == 5.0
    assert case.price == today_basis * 5.0
    # The whole history moves to the same basis, so own-history multiples agree.
    assert (
        case.prepared.market_data.daily_history[0].close == adjusted.bars[0].close * 5
    )


def test_no_price_from_after_the_date_and_no_stale_quote():
    case = build_case("EX", _issuer(), _prices(), date(2025, 6, 2))
    history = case.prepared.market_data.daily_history
    assert history[-1].day == date(2025, 6, 2)
    assert case.prepared.market_data.quote.price_as_of.date() == date(2025, 6, 2)

    stale = PriceSource(
        bars=[PriceBar(day=date(2025, 1, 2), close=10.0)],
        splits=[],
        fetched_at=FETCHED,
    )
    gone = build_case("EX", _issuer(), stale, date(2025, 6, 2))
    assert gone.price is None and gone.prepared.market_data.quote is None
    assert any("too old" in gap for gap in gone.prepared.data_gaps)


def test_a_case_runs_the_production_valuation_without_a_model():
    facts = _company_facts()
    gaap = facts["facts"]["us-gaap"]
    gaap["CashAndCashEquivalentsAtCarryingValue"] = {
        "units": {"USD": [_row(None, "2025-12-31", 10.0, K26, "2026-02-01", "10-K")]}
    }
    case = build_case("EX", _issuer(facts=facts), _prices(), date(2026, 6, 1))
    row = value_case(case, _policy())
    assert row["eligibility"] == "eligible"
    assert row["label"] in {"undervalued", "fairly_valued", "overvalued"}
    assert row["range_low"] <= row["value_per_share"] <= row["range_high"]
    assert row["latest_fiscal_year_end"] == "2025-12-31"
    json.dumps(row)  # rows are written as JSON lines


def test_frozen_files_are_hashed_and_read_back(tmp_path):
    store = SourceStore(tmp_path)
    store._write(
        "prices/EX.json",
        {
            "fetched_at": FETCHED.isoformat(),
            "bars": [{"day": "2025-01-02", "close": 10.0, "dividend": 0.0}],
            "splits": [["2025-03-03", 2.0]],
        },
    )
    prices = store.prices("EX")
    assert prices.splits == [(date(2025, 3, 3), 2.0)]
    assert len(store.manifest()["prices/EX.json"]["sha256"]) == 64


async def test_split_history_reads_ratios_by_eastern_day():
    import pandas as pd

    from app.market_data.yfinance_provider import YFinanceMarketHistoryProvider

    series = pd.Series(
        [10.0, 0.0],
        index=pd.to_datetime(["2014-01-22", "2015-01-02"]).tz_localize(
            "America/New_York"
        ),
    )

    class _Ticker:
        splits = series

    provider = YFinanceMarketHistoryProvider(ticker_factory=lambda _: _Ticker())
    assert await provider.split_history("MA") == [(date(2014, 1, 22), 10.0)]
