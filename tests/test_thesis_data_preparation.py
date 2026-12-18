"""Thesis data preparation: normalization, eligibility, reuse, and the subgraph."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.exc import DBAPIError

from app.agents.asset_thesis.data_preparation import ThesisDataPreparationGraph
from app.agents.asset_thesis.data_preparation.freshness import (
    company_facts_are_fresh,
    earnings_date_is_fresh,
    history_is_fresh,
    is_market_open,
    last_close,
    quote_is_fresh,
)
from app.agents.asset_thesis.data_preparation.readiness import ineligibility_reason
from app.agents.asset_thesis.data_preparation.tools import (
    CompanyFactsTool,
    MarketDataTool,
)
from app.agents.asset_thesis.rag.corpus_selector import SecFilingCorpusSelector
from app.domain.schemas.thesis_data import PriceBar, SecEntity
from app.domain.schemas.thesis_rag import FilingCorpusManifest
from app.infrastructure.db.database import Database
from app.infrastructure.db.source_data_repository import (
    SourceDataRecord,
    SourceDataRepository,
)
from app.market_data.providers import MarketDataProviderError
from app.market_data.sec_company_facts import normalize_company_facts
from app.market_data.sec_edgar_provider import SecSourceNotFoundError

CIK = "0000000123"
# Thursday 2026-07-02 14:00 ET (market open) and 18:00 ET (closed).
OPEN_AS_OF = datetime(2026, 7, 2, 18, 0, tzinfo=UTC)
CLOSED_AS_OF = datetime(2026, 7, 2, 22, 0, tzinfo=UTC)


def _row(start: str | None, end: str, val: float, accn: str, filed: str, form: str):
    row = {"end": end, "val": val, "accn": accn, "filed": filed, "form": form}
    if start:
        row["start"] = start
    return row


def _usd(*rows: dict[str, Any]) -> dict[str, Any]:
    return {"units": {"USD": list(rows)}}


K24, K25, K26, Q26 = "a-24", "a-25", "a-26", "q-26"


def _company_facts(*, operating_income_2025: float = 40.0) -> dict[str, Any]:
    annual = [
        ("2023-01-01", "2023-12-31", K24, "2024-02-01"),
        ("2024-01-01", "2024-12-31", K25, "2025-02-01"),
        ("2025-01-01", "2025-12-31", K26, "2026-02-01"),
    ]
    return {
        "facts": {
            "dei": {
                "EntityCommonStockSharesOutstanding": {
                    "units": {
                        "shares": [
                            _row(None, "2026-01-20", 50.0, K26, "2026-02-01", "10-K"),
                            _row(None, "2026-04-20", 49.0, Q26, "2026-05-01", "10-Q"),
                        ]
                    }
                }
            },
            "us-gaap": {
                # Older years use SalesRevenueNet; the issuer then switched concepts.
                "SalesRevenueNet": _usd(
                    _row("2023-01-01", "2023-12-31", 100.0, K24, "2024-02-01", "10-K"),
                ),
                "RevenueFromContractWithCustomerExcludingAssessedTax": _usd(
                    _row("2024-01-01", "2024-12-31", 110.0, K25, "2025-02-01", "10-K"),
                    # A later 10-K restates 2024; the latest filed value wins.
                    _row("2024-01-01", "2024-12-31", 111.0, K26, "2026-02-01", "10-K"),
                    _row("2025-01-01", "2025-12-31", 120.0, K26, "2026-02-01", "10-K"),
                    _row("2025-01-01", "2025-03-31", 28.0, Q26, "2026-05-01", "10-Q"),
                    _row("2026-01-01", "2026-03-31", 31.0, Q26, "2026-05-01", "10-Q"),
                    # Filed after as_of: must be ignored.
                    _row(
                        "2026-04-01", "2026-06-30", 33.0, "late", "2026-08-01", "10-Q"
                    ),
                ),
                "OperatingIncomeLoss": _usd(
                    *[_row(s, e, 30.0, a, f, "10-K") for s, e, a, f in annual[:2]],
                    _row(
                        "2025-01-01",
                        "2025-12-31",
                        operating_income_2025,
                        K26,
                        "2026-02-01",
                        "10-K",
                    ),
                ),
                "NetCashProvidedByUsedInOperatingActivities": _usd(
                    *[_row(s, e, 35.0, a, f, "10-K") for s, e, a, f in annual]
                ),
                "PaymentsToAcquirePropertyPlantAndEquipment": _usd(
                    *[_row(s, e, 5.0, a, f, "10-K") for s, e, a, f in annual]
                ),
                "AssetsCurrent": _usd(
                    _row(None, "2025-12-31", 70.0, K26, "2026-02-01", "10-K"),
                    _row(None, "2026-03-31", 72.0, Q26, "2026-05-01", "10-Q"),
                ),
                "LongTermDebt": _usd(
                    _row(None, "2025-12-31", 20.0, K26, "2026-02-01", "10-K"),
                ),
                "CommercialPaper": _usd(
                    _row(None, "2025-12-31", 3.0, K26, "2026-02-01", "10-K"),
                ),
            },
        }
    }


def _normalize(**changes: Any):
    values: dict[str, Any] = {
        "cik": CIK,
        "as_of": CLOSED_AS_OF,
        "retrieved_at": CLOSED_AS_OF,
        "available_accessions": {K24, K25, K26, Q26},
        "latest_periodic_accession": Q26,
    }
    values.update(changes)
    payload = values.pop("payload", _company_facts())
    return normalize_company_facts(payload, **values)


def _value(items, metric: str, end: date) -> float | None:
    return next(
        item.value for item in items if item.metric == metric and item.period_end == end
    )


def test_company_facts_use_concept_fallbacks_restatements_and_as_of_filter():
    financials = _normalize()

    assert financials.fiscal_year_ends == [
        date(2025, 12, 31),
        date(2024, 12, 31),
        date(2023, 12, 31),
    ]
    assert _value(financials.annual, "revenue", date(2023, 12, 31)) == 100.0
    assert _value(financials.annual, "revenue", date(2024, 12, 31)) == 111.0
    quarter_ends = {item.period_end for item in financials.quarterly}
    assert quarter_ends == {date(2026, 3, 31), date(2025, 3, 31)}
    assert all(item.value != 33.0 for item in financials.quarterly)

    debt = next(
        item
        for item in financials.balance_sheet
        if item.metric == "total_debt" and item.period_end == date(2025, 12, 31)
    )
    assert debt.value == 23.0
    assert len(debt.evidence_ids) == 2
    shares = next(
        i for i in financials.balance_sheet if i.metric == "shares_outstanding"
    )
    assert (shares.value, shares.period_end) == (49.0, date(2026, 4, 20))

    cited = {record.evidence_id for record in financials.evidence}
    referenced = {
        ref
        for item in [
            *financials.annual,
            *financials.balance_sheet,
            *financials.quarterly,
        ]
        for ref in item.evidence_ids
    }
    assert referenced == cited
    assert financials.reports_us_gaap and financials.reports_usd


def test_year_to_date_pairs_the_same_months_of_both_years():
    payload = _company_facts()
    concept = "RevenueFromContractWithCustomerExcludingAssessedTax"
    rows = payload["facts"]["us-gaap"][concept]["units"]["USD"]
    financials = _normalize(payload=payload)
    assert [(i.period_end, i.value) for i in financials.year_to_date] == [
        (date(2026, 3, 31), 31.0),
        (date(2025, 3, 31), 28.0),
    ]
    assert financials.restated_metrics == []
    # Last year's 10-Q said 40 for the months the new 10-Q puts at 28.
    rows.append(_row("2025-01-01", "2025-03-31", 40.0, K26, "2026-02-01", "10-Q"))
    assert _normalize(payload=payload).restated_metrics == ["revenue"]
    # Without last year's months there is nothing to compare with.
    rows[:] = [row for row in rows if row["end"] != "2025-03-31"]
    assert _normalize(payload=payload).year_to_date == []


def test_quarters_older_than_the_latest_year_are_not_the_latest_quarter():
    payload = _company_facts()
    rows = payload["facts"]["us-gaap"][
        "RevenueFromContractWithCustomerExcludingAssessedTax"
    ]["units"]["USD"]
    rows[:] = [row for row in rows if not row["end"].endswith(("03-31", "06-30"))]
    rows.append(_row("2014-07-01", "2014-09-30", 9.0, K24, "2024-02-01", "10-Q"))
    financials = _normalize(payload=payload)
    assert financials.quarterly == [] and financials.year_to_date == []
    assert any("No recent three-month revenue" in gap for gap in financials.gaps)


def test_missing_company_facts_are_null_with_reasons_never_zero():
    financials = _normalize()
    tax = next(
        item
        for item in financials.annual
        if item.metric == "income_tax_expense" and item.period_end == date(2025, 12, 31)
    )
    assert tax.value is None
    assert tax.unavailable_reason
    assert any("income_tax_expense" in gap for gap in financials.gaps)


def test_without_an_accession_list_facts_filed_on_or_after_as_of_are_excluded():
    financials = _normalize(
        available_accessions=None, as_of=datetime(2026, 2, 1, 15, tzinfo=UTC)
    )
    assert date(2025, 12, 31) not in financials.fiscal_year_ends


def _entity(sic: str | None = "7372") -> SecEntity:
    return SecEntity(cik=CIK, name="Example Corp", sic=sic, sic_description="Banks")


def test_eligibility_excludes_financials_short_history_and_losses():
    assert ineligibility_reason(_entity(), _normalize()) is None
    assert "SIC 6021" in (ineligibility_reason(_entity("6021"), _normalize()) or "")
    assert "unavailable" in (ineligibility_reason(_entity(), None) or "")
    short = _normalize(available_accessions={K25, K26, Q26})
    assert "2 complete fiscal years" in (ineligibility_reason(_entity(), short) or "")
    loss = _normalize(payload=_company_facts(operating_income_2025=-1.0))
    assert "operating loss" in (ineligibility_reason(_entity(), loss) or "")


@pytest.mark.parametrize(
    ("observed", "as_of", "fresh"),
    [
        (OPEN_AS_OF - timedelta(minutes=5), OPEN_AS_OF, True),
        (OPEN_AS_OF - timedelta(minutes=20), OPEN_AS_OF, False),
        (OPEN_AS_OF + timedelta(seconds=1), OPEN_AS_OF, False),
        # Closed market: the 16:00 ET close of the same day is fresh.
        (datetime(2026, 7, 2, 20, 0, tzinfo=UTC), CLOSED_AS_OF, True),
        (datetime(2026, 7, 2, 19, 0, tzinfo=UTC), CLOSED_AS_OF, False),
        # Saturday: Friday's close is the last close.
        (
            datetime(2026, 7, 3, 20, 0, tzinfo=UTC),
            datetime(2026, 7, 4, 15, 0, tzinfo=UTC),
            True,
        ),
    ],
)
def test_quote_freshness_follows_market_hours(observed, as_of, fresh):
    assert quote_is_fresh(observed, as_of, max_age=timedelta(minutes=15)) is fresh


def test_session_history_earnings_and_facts_freshness():
    assert is_market_open(OPEN_AS_OF) and not is_market_open(CLOSED_AS_OF)
    assert last_close(OPEN_AS_OF).date() == date(2026, 7, 1)
    assert history_is_fresh(date(2026, 7, 2), CLOSED_AS_OF)
    assert not history_is_fresh(date(2026, 7, 1), CLOSED_AS_OF)
    assert history_is_fresh(date(2026, 7, 1), OPEN_AS_OF)
    assert earnings_date_is_fresh(CLOSED_AS_OF, date(2026, 7, 30), CLOSED_AS_OF)
    assert not earnings_date_is_fresh(
        CLOSED_AS_OF - timedelta(days=1), date(2026, 7, 30), CLOSED_AS_OF
    )
    assert not earnings_date_is_fresh(CLOSED_AS_OF, date(2026, 6, 30), CLOSED_AS_OF)
    assert company_facts_are_fresh(Q26, Q26)
    assert not company_facts_are_fresh(K26, Q26)


@pytest.fixture
async def repository(tmp_path: Path):
    database = Database(tmp_path / "source.db")
    yield SourceDataRepository(database)
    await database.close()


def _record(kind: Any, observed: datetime, payload: dict[str, Any], **changes):
    values: dict[str, Any] = {
        "asset": "EXM",
        "issuer_cik": None,
        "source": "fake",
        "kind": kind,
        "observed_at": observed,
        "retrieved_at": observed,
        "payload_version": "market-history-v1",
        "source_version": None,
        "payload": payload,
    }
    values.update(changes)
    return SourceDataRecord(**values)


async def test_repository_is_append_only_and_bounded_by_as_of(repository):
    early = datetime(2026, 7, 1, 20, tzinfo=UTC)
    late = datetime(2026, 7, 2, 20, tzinfo=UTC)
    await repository.append(_record("quote", early, {"price": 1.0}))
    await repository.append(_record("quote", late, {"price": 2.0}))

    rows = await repository.newest(
        asset="EXM",
        kind="quote",
        source="fake",
        payload_version="market-history-v1",
        observed_at_most=early + timedelta(hours=1),
    )
    assert [row.payload["price"] for row in rows] == [1.0]
    assert rows[0].observed_at == early

    async with repository._database.session_factory() as session:
        with pytest.raises(DBAPIError, match="immutable"):
            await session.execute(
                __import__("sqlalchemy").text(
                    "UPDATE source_data_record SET payload_json = '{}'"
                )
            )


class _FakeMarket:
    name = "fake"

    def __init__(self, bars: list[PriceBar], minutes=None, earnings=None) -> None:
        self.bars = bars
        self.minutes = minutes or []
        self.earnings = earnings
        self.calls: list[str] = []

    async def daily_history(self, asset: str, *, period: str) -> list[PriceBar]:
        self.calls.append("daily")
        return self.bars

    async def intraday_minutes(self, asset: str):
        self.calls.append("intraday")
        return self.minutes

    async def next_earnings_date(self, asset: str):
        self.calls.append("earnings")
        if isinstance(self.earnings, Exception):
            raise self.earnings
        return self.earnings


def _bars(*days: int) -> list[PriceBar]:
    return [
        PriceBar(
            day=date(2026, 7, day), close=100.0 + day, dividend=0.5 if day == 1 else 0
        )
        for day in days
    ]


def _market_tool(provider, repository, now: datetime) -> MarketDataTool:
    return MarketDataTool(
        provider,
        repository,
        history_period="5y",
        quote_max_age=timedelta(minutes=15),
        clock=lambda: now,
    )


async def test_closed_market_uses_the_daily_close_and_reuses_stored_history(repository):
    provider = _FakeMarket(_bars(1, 2, 3), earnings=date(2026, 7, 30))
    tool = _market_tool(provider, repository, CLOSED_AS_OF)

    market = await tool.prepare("EXM", CLOSED_AS_OF)
    # The July 3 bar closes after as_of and is excluded.
    assert [bar.day for bar in market.daily_history] == [
        date(2026, 7, 1),
        date(2026, 7, 2),
    ]
    assert market.quote is not None
    assert (market.quote.price, market.quote.basis) == (102.0, "daily_close")
    assert market.quote.price_as_of <= CLOSED_AS_OF
    assert market.next_earnings is not None
    assert market.next_earnings.event_date == date(2026, 7, 30)
    assert market.next_earnings.observed_at == CLOSED_AS_OF

    provider.calls.clear()
    again = await tool.prepare("EXM", CLOSED_AS_OF + timedelta(minutes=30))
    assert provider.calls == []
    assert again.quote == market.quote


async def test_replay_of_a_past_as_of_ignores_calendars_stored_later(repository):
    provider = _FakeMarket(_bars(1, 2, 3), earnings=date(2026, 7, 30))
    first = await _market_tool(provider, repository, CLOSED_AS_OF).prepare(
        "EXM", CLOSED_AS_OF
    )
    # A later run stores a newer calendar row.
    later = CLOSED_AS_OF + timedelta(days=3)
    provider.earnings = date(2026, 10, 29)
    await _market_tool(provider, repository, later).prepare("EXM", later)

    provider.calls.clear()
    replay = await _market_tool(
        provider, repository, CLOSED_AS_OF + timedelta(days=5)
    ).prepare("EXM", CLOSED_AS_OF)
    assert replay.next_earnings == first.next_earnings
    assert "earnings" not in provider.calls


async def test_open_market_uses_the_last_finished_minute_bar(repository):
    minutes = [
        (OPEN_AS_OF - timedelta(minutes=3), 150.0),
        (OPEN_AS_OF - timedelta(minutes=1), 151.0),
        (OPEN_AS_OF - timedelta(seconds=30), 999.0),  # still open at as_of
    ]
    provider = _FakeMarket(
        _bars(1), minutes=minutes, earnings=MarketDataProviderError()
    )
    tool = _market_tool(provider, repository, OPEN_AS_OF)

    market = await tool.prepare("EXM", OPEN_AS_OF)
    assert market.quote is not None
    assert (market.quote.price, market.quote.basis) == (151.0, "intraday_minute")
    assert market.quote.price_as_of == OPEN_AS_OF
    assert any("earnings date is unavailable" in gap for gap in market.gaps)


class _FakeSec:
    def __init__(self, documents: dict[str, bytes] | None = None) -> None:
        self.documents = documents or {}
        self.facts_calls = 0

    async def resolve_cik(self, asset: str) -> str:
        return CIK

    async def issuer_filings(self, cik: str, as_of: datetime):
        return _entity(), FILINGS

    async def company_facts(self, cik: str) -> dict[str, Any]:
        self.facts_calls += 1
        return _company_facts()

    async def html_exhibits(self, cik: str, accession: str) -> list[str]:
        return [_url(accession, "d1ex991.htm")]

    async def document(self, url: str) -> bytes:
        if url not in self.documents:
            raise SecSourceNotFoundError(url)
        return self.documents[url]


def _filing(form: str, filed: str, accession: str, document: str) -> dict[str, Any]:
    return {
        "form": form,
        "filingDate": filed,
        "acceptanceDateTime": f"{filed}T21:00:00.000Z",
        "accessionNumber": accession,
        "primaryDocument": document,
        "reportDate": "2026-03-31" if form == "10-Q" else "",
    }


FILINGS = [
    _filing("10-K", "2024-02-01", K24, "k24.htm"),
    _filing("10-K", "2025-02-01", K25, "k25.htm"),
    _filing("10-K", "2026-02-01", K26, "k.htm"),
    _filing("10-Q", "2026-05-01", Q26, "q.htm"),
    _filing("8-K", "2026-06-15", "e-26", "e.htm"),
]


class _FakeIngestion:
    def __init__(self) -> None:
        self.documents: list[Any] = []

    async def ingest_documents(self, *, asset, as_of, documents):
        self.documents = list(documents)
        return FilingCorpusManifest(
            corpus_id="corpus-1",
            asset=asset,
            issuer_cik=CIK,
            as_of=as_of,
            documents=[],
            index_version="index-1",
            status="ready",
        )


def _url(accession: str, name: str) -> str:
    folder = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/123/{folder}/{name}"


async def test_corpus_selector_fetches_documents_exhibits_and_records_gaps():
    sec = _FakeSec(
        {
            _url(K26, "k.htm"): b"<html>10-K</html>",
            _url(Q26, "q.htm"): b"<html>10-Q</html>",
            _url("e-26", "d1ex991.htm"): b"<html>ex</html>",
        }
    )
    ingestion = _FakeIngestion()
    selection = await SecFilingCorpusSelector(sec, ingestion).prepare(  # type: ignore[arg-type]
        asset="EXM", cik=CIK, as_of=CLOSED_AS_OF, filings=FILINGS
    )

    assert (selection.latest_10k, selection.subsequent_10q) == (K26, Q26)
    assert selection.recent_8k == ["e-26"]
    forms = [(doc.form, doc.exhibit_type) for doc, _ in ingestion.documents]
    assert forms == [("10-K", None), ("10-Q", None), ("8-K", "EX-99.1")]
    assert ingestion.documents[1][0].report_period_end == date(2026, 3, 31)
    assert any("e.htm was not found" in gap for gap in selection.gaps)
    assert selection.manifest is not None and selection.exhibits == 1


async def test_company_facts_tool_reuses_records_until_a_new_periodic_filing(
    repository,
):
    sec = _FakeSec()
    tool = CompanyFactsTool(sec, repository, clock=lambda: CLOSED_AS_OF)  # type: ignore[arg-type]
    kwargs = {
        "asset": "EXM",
        "cik": CIK,
        "as_of": CLOSED_AS_OF,
        "available_accessions": {K24, K25, K26, Q26},
    }
    first = await tool.prepare(**kwargs, latest_periodic_accession=Q26)
    again = await tool.prepare(**kwargs, latest_periodic_accession=Q26)
    assert sec.facts_calls == 1
    assert again == first
    await tool.prepare(**kwargs, latest_periodic_accession="q-newer")
    assert sec.facts_calls == 2


async def test_data_preparation_graph_returns_prepared_data_and_evidence(repository):
    sec = _FakeSec(
        {
            _url(K26, "k.htm"): b"<html>10-K</html>",
            _url(Q26, "q.htm"): b"<html>10-Q</html>",
        }
    )
    graph = ThesisDataPreparationGraph(
        sec,  # type: ignore[arg-type]
        SecFilingCorpusSelector(sec, _FakeIngestion()),  # type: ignore[arg-type]
        CompanyFactsTool(sec, repository, clock=lambda: CLOSED_AS_OF),  # type: ignore[arg-type]
        _market_tool(_FakeMarket(_bars(1, 2), earnings=None), repository, CLOSED_AS_OF),
    )
    output = await graph.ainvoke(
        {"asset": "EXM", "research_id": "r1", "as_of": CLOSED_AS_OF}
    )
    prepared = output["prepared_data"]

    assert prepared.valuation_eligibility == "eligible"
    assert prepared.entity is not None and prepared.entity.cik == CIK
    assert prepared.filings_index is not None
    assert prepared.filings_index.accession_numbers == [K26, Q26, "e-26"]
    assert prepared.coverage.latest_10k.status == "complete"
    assert prepared.coverage.complete_financial_years == [2025, 2024, 2023]
    quote_id = prepared.market_data.quote.evidence.evidence_id
    assert prepared.coverage.market_price.evidence_ids == [quote_id]
    evidence_ids = {record.evidence_id for record in output["evidence"]}
    assert quote_id in evidence_ids
    assert {r.evidence_id for r in prepared.financials.evidence} <= evidence_ids


async def test_data_preparation_graph_adds_expectations_from_stored_records(
    repository,
):
    from app.agents.asset_thesis.data_preparation.expectations import ExpectationsPolicy
    from app.agents.asset_thesis.data_preparation.tools import ExpectationsTool
    from app.domain.schemas.market_expectations import (
        AnalystTargetAction,
        ExpectationsSnapshot,
    )

    class _Expectations:
        name = "fake"
        calls = 0

        async def snapshot(self, asset, *, earnings_after, reference_price):
            self.calls += 1
            return ExpectationsSnapshot(
                provider="fake",
                observed_at=CLOSED_AS_OF,
                target_actions=[
                    AnalystTargetAction(
                        firm="A",
                        announced_at=CLOSED_AS_OF - timedelta(days=3),
                        price_target=120.0,
                    )
                ],
            )

    sec = _FakeSec({_url(K26, "k.htm"): b"<html>10-K</html>"})
    provider = _Expectations()
    tool = ExpectationsTool(
        provider,  # type: ignore[arg-type]
        repository,
        policy=ExpectationsPolicy(
            target_window_days=365,
            split_min_firms=8,
            max_option_spread=0.25,
            earnings_moves=8,
            revenue_base_tolerance=0.01,
        ),
        max_age=timedelta(minutes=60),
        clock=lambda: CLOSED_AS_OF,
    )
    graph = ThesisDataPreparationGraph(
        sec,  # type: ignore[arg-type]
        SecFilingCorpusSelector(sec, _FakeIngestion()),  # type: ignore[arg-type]
        CompanyFactsTool(sec, repository, clock=lambda: CLOSED_AS_OF),  # type: ignore[arg-type]
        _market_tool(_FakeMarket(_bars(1, 2), earnings=None), repository, CLOSED_AS_OF),
        tool,
    )
    state = {"asset": "EXM", "research_id": "r1", "as_of": CLOSED_AS_OF}
    output = await graph.ainvoke(state)
    expectations = output["prepared_data"].expectations
    assert expectations is not None and expectations.targets.firms == 1
    target_ids = {e.evidence_id for e in expectations.evidence}
    assert target_ids and target_ids <= {r.evidence_id for r in output["evidence"]}

    await graph.ainvoke(state)  # the stored snapshot is reused
    assert provider.calls == 1


async def test_yfinance_history_provider_normalizes_frames_to_eastern_days():
    import pandas as pd

    from app.market_data.yfinance_provider import YFinanceMarketHistoryProvider

    index = pd.DatetimeIndex(
        ["2026-07-01 00:00", "2026-07-02 00:00"], tz="America/New_York"
    )
    daily = pd.DataFrame(
        {"Close": [101.0, float("nan")], "Dividends": [0.5, 0.0]}, index=index
    )
    minutes = pd.DataFrame(
        {"Close": [150.0]},
        index=pd.DatetimeIndex(["2026-07-02 13:59"], tz="America/New_York"),
    )

    class _Ticker:
        calendar = {"Earnings Date": [date(2026, 7, 30), date(2026, 7, 31)]}

        def history(self, **kwargs):
            return minutes if kwargs["interval"] == "1m" else daily

    provider = YFinanceMarketHistoryProvider(lambda _symbol: _Ticker())
    bars = await provider.daily_history("exm", period="5y")
    assert bars == [PriceBar(day=date(2026, 7, 1), close=101.0, dividend=0.5)]
    ((started, close),) = await provider.intraday_minutes("exm")
    assert close == 150.0 and started.utcoffset() is not None
    assert await provider.next_earnings_date("exm") == date(2026, 7, 30)


def test_exhibit_names_with_extra_x_are_recognized():
    from app.agents.asset_thesis.rag.corpus_selector import _exhibit_type

    assert _exhibit_type("ma09302026-exx991xearnings.htm") == "EX-99.1"
    assert _exhibit_type("d123ex99-1.htm") == "EX-99.1"
    assert _exhibit_type("exhibit101.htm") == "EX-10.1"
    assert _exhibit_type("ma-20261029.htm") is None


def test_net_income_falls_back_to_profit_loss():
    payload = _company_facts()
    payload["facts"]["us-gaap"]["ProfitLoss"] = _usd(
        _row("2025-01-01", "2025-12-31", 25.0, K26, "2026-02-01", "10-K")
    )
    financials = _normalize(payload=payload)
    assert _value(financials.annual, "net_income", date(2025, 12, 31)) == 25.0


def test_stale_share_counts_fall_back_to_recent_diluted_shares():
    payload = _company_facts()
    payload["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"]["shares"] = [
        _row(None, "2010-10-27", 122.0, "old", "2010-10-30", "10-Q")
    ]
    payload["facts"]["us-gaap"]["WeightedAverageNumberOfDilutedSharesOutstanding"] = {
        "units": {
            "shares": [
                _row("2026-01-01", "2026-03-31", 884.0, Q26, "2026-05-01", "10-Q"),
                _row("2025-01-01", "2025-12-31", 900.0, K26, "2026-02-01", "10-K"),
            ]
        }
    }
    shares = next(
        item
        for item in _normalize(payload=payload).balance_sheet
        if item.metric == "shares_outstanding"
    )
    assert (shares.value, shares.period_end) == (884.0, date(2026, 3, 31))


def test_share_classes_reported_in_one_filing_are_summed():
    payload = _company_facts()
    payload["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"]["shares"] = [
        _row(None, "2026-04-20", 40.0, Q26, "2026-05-01", "10-Q"),
        _row(None, "2026-04-20", 9.0, Q26, "2026-05-01", "10-Q"),
    ]
    shares = next(
        item
        for item in _normalize(payload=payload).balance_sheet
        if item.metric == "shares_outstanding"
    )
    assert shares.value == 49.0
    assert len(shares.evidence_ids) == 2


def _rich_financials():
    """Three fiscal years with tax, pre-tax income and cash: FY2025 revenue 120."""
    payload = _company_facts()
    gaap = payload["facts"]["us-gaap"]
    gaap["NetIncomeLoss"] = _usd(
        _row("2025-01-01", "2025-12-31", 30.0, K26, "2026-02-01", "10-K"),
        _row("2024-01-01", "2024-12-31", 25.0, K26, "2026-02-01", "10-K"),
        _row("2023-01-01", "2023-12-31", 24.0, K26, "2026-02-01", "10-K"),
    )
    gaap["IncomeTaxExpenseBenefit"] = _usd(
        _row("2025-01-01", "2025-12-31", 8.0, K26, "2026-02-01", "10-K")
    )
    gaap[
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
    ] = _usd(_row("2025-01-01", "2025-12-31", 40.0, K26, "2026-02-01", "10-K"))
    gaap["CashAndCashEquivalentsAtCarryingValue"] = _usd(
        _row(None, "2025-12-31", 10.0, K26, "2026-02-01", "10-K"),
        _row(None, "2026-03-31", 12.0, "q-26", "2026-05-01", "10-Q"),
    )
    return _normalize(payload=payload)
