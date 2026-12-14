"""Rebuild a company's prepared data as it was on a past date.

Uses the production filters and normalizer, so the backtest values exactly
what the live app would have valued on that day:

- filings count only if accepted by ``as_of`` (``filing_available``);
- Company Facts keep only values from those filings: as reported then, not as
  later restated (``normalize_company_facts``);
- prices are the closes up to ``as_of``. yfinance adjusts old prices for later
  stock splits, but SEC share counts are as reported, so prices are multiplied
  back by every split after ``as_of`` to put both on that day's share basis.

Known gap: the issuer's SIC code is today's, not the historical one.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from math import prod

from app.agents.asset_thesis.data_preparation.freshness import EASTERN, session_close
from app.agents.asset_thesis.data_preparation.readiness import build_prepared_data
from app.agents.asset_thesis.rag.corpus_selector import CorpusSelection
from app.agents.asset_thesis.state import PreparedThesisData
from app.domain.schemas.asset_thesis import MarketPriceEvidence
from app.domain.schemas.thesis_data import MarketQuote, PreparedMarketData, PriceBar
from app.market_data.sec_company_facts import normalize_company_facts
from app.market_data.sec_edgar_provider import (
    filing_available,
    latest_periodic_accession,
)
from backtest.sources import IssuerSource, PriceSource

PROVIDER = "yfinance"
# The backtest values a company in the evening, after that day's close.
AS_OF_TIME = time(18, 0)
# A last close older than this (holidays included) means no usable price.
_MAX_PRICE_AGE = timedelta(days=5)


@dataclass(frozen=True)
class BacktestCase:
    ticker: str
    as_of: datetime
    prepared: PreparedThesisData
    split_factor: float
    price: float | None


def as_of_moment(day: date) -> datetime:
    return datetime.combine(day, AS_OF_TIME, tzinfo=EASTERN)


def build_case(
    ticker: str, issuer: IssuerSource, prices: PriceSource, day: date
) -> BacktestCase:
    as_of = as_of_moment(day)
    filings = [row for row in issuer.filings if filing_available(row, as_of)]
    financials = normalize_company_facts(
        issuer.company_facts,
        cik=issuer.entity.cik,
        as_of=as_of,
        retrieved_at=issuer.fetched_at,
        available_accessions={str(row["accessionNumber"]) for row in filings},
        latest_periodic_accession=latest_periodic_accession(filings),
    )
    market, factor = _market_as_of(ticker, prices, day)
    prepared = build_prepared_data(
        entity=issuer.entity,
        selection=CorpusSelection(gaps=["Backtest: filings are not indexed."]),
        financials=financials,
        market=market,
    )
    quote = market.quote
    return BacktestCase(
        ticker=ticker,
        as_of=as_of,
        prepared=prepared,
        split_factor=factor,
        price=quote.price if quote else None,
    )


def split_factor_after(splits: list[tuple[date, float]], day: date) -> float:
    """How many of today's shares one share on ``day`` became."""
    return prod(ratio for split_day, ratio in splits if split_day > day)


def _market_as_of(
    ticker: str, prices: PriceSource, day: date
) -> tuple[PreparedMarketData, float]:
    factor = split_factor_after(prices.splits, day)
    bars = [
        PriceBar(day=bar.day, close=bar.close * factor, dividend=bar.dividend * factor)
        for bar in prices.bars
        if bar.day <= day
    ]
    gaps = ["Backtest: scheduled earnings dates have no history."]
    if not bars:
        gaps.append("No completed daily price bar exists by as_of.")
        return PreparedMarketData(
            provider=PROVIDER,
            quote=None,
            daily_history=[],
            history_evidence=None,
            gaps=gaps,
        ), factor
    last = bars[-1]
    closed_at = session_close(last.day)
    history_evidence = _evidence(
        f"price-history:{PROVIDER}:{ticker}:daily:{bars[0].day}:{last.day}",
        f"https://finance.yahoo.com/quote/{ticker}/history",
        closed_at,
        prices,
    )
    quote = None
    if day - last.day <= _MAX_PRICE_AGE:
        quote = MarketQuote(
            price=last.close,
            price_as_of=closed_at,
            basis="daily_close",
            evidence=_evidence(
                f"price:{PROVIDER}:{ticker}:{closed_at.isoformat()}",
                f"https://finance.yahoo.com/quote/{ticker}",
                closed_at,
                prices,
            ),
        )
    else:
        gaps.append(f"The last close ({last.day}) is too old for as_of.")
    return PreparedMarketData(
        provider=PROVIDER,
        quote=quote,
        daily_history=bars,
        history_evidence=history_evidence,
        gaps=gaps,
    ), factor


def _evidence(
    evidence_id: str, url: str, price_as_of: datetime, prices: PriceSource
) -> MarketPriceEvidence:
    return MarketPriceEvidence(
        evidence_id=evidence_id,
        url=url,
        retrieved_at=prices.fetched_at,
        provider=PROVIDER,
        price_as_of=price_as_of,
    )
