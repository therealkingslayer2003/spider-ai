"""Source-data tools: reuse a fresh stored record, otherwise fetch and append.

The tools own reuse; providers only fetch and normalize. Stored records are
immutable, so a resumed run or a replay never sees data newer than its as_of.
"""

import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.domain.schemas.asset_thesis import (
    MarketCalendarEvidence,
    MarketPriceEvidence,
)
from app.domain.schemas.market_expectations import (
    ExpectationsSnapshot,
)
from app.domain.schemas.thesis_data import (
    MarketQuote,
    PreparedExpectations,
    PreparedFinancials,
    PreparedMarketData,
    PriceBar,
)
from app.infrastructure.db.source_data_repository import (
    SourceDataRecord,
    SourceDataRepository,
)
from app.market_data.providers import MarketDataProviderError, MarketHistoryProvider
from app.market_data.sec_company_facts import (
    NORMALIZER_VERSION,
    normalize_company_facts,
)
from app.market_data.sec_edgar_provider import SecEdgarClient
from app.market_data.yfinance_expectations import YFinanceExpectationsProvider
from app.workflows.asset_thesis.data_preparation.expectations import (
    ExpectationsPolicy,
    build_expectations,
)
from app.workflows.asset_thesis.data_preparation.freshness import (
    EASTERN,
    company_facts_are_fresh,
    earnings_date_is_fresh,
    history_is_fresh,
    is_market_open,
    quote_is_fresh,
    session_close,
)

logger = logging.getLogger(__name__)

MARKET_PAYLOAD_VERSION = "market-history-v1"
EXPECTATIONS_PAYLOAD_VERSION = "expectations-v4"
_MINUTE = timedelta(minutes=1)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class MarketDataTool:
    def __init__(
        self,
        provider: MarketHistoryProvider,
        repository: SourceDataRepository,
        *,
        history_period: str,
        quote_max_age: timedelta,
        benchmark: str | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._provider = provider
        self._repository = repository
        self._benchmark = benchmark
        self._history_period = history_period
        self._quote_max_age = quote_max_age
        self._clock = clock

    async def prepare(self, asset: str, as_of: datetime) -> PreparedMarketData:
        gaps: list[str] = []
        bars, history_record = await self._daily_history(asset, as_of, gaps)
        history_evidence = (
            self._history_evidence(asset, bars, history_record.retrieved_at)
            if bars and history_record is not None
            else None
        )
        quote = await self._quote(asset, as_of, bars, history_record, gaps)
        next_earnings = await self.next_earnings(asset, as_of, gaps)
        benchmark: list[PriceBar] = []
        if self._benchmark is not None:
            benchmark_gaps: list[str] = []
            benchmark, _ = await self._daily_history(
                self._benchmark, as_of, benchmark_gaps
            )
            gaps.extend(f"Benchmark {self._benchmark}: {g}" for g in benchmark_gaps)
        return PreparedMarketData(
            provider=self._provider.name,
            quote=quote,
            daily_history=bars,
            history_evidence=history_evidence,
            next_earnings=next_earnings,
            benchmark_symbol=self._benchmark,
            benchmark_history=benchmark,
            gaps=gaps,
        )

    async def _daily_history(
        self, asset: str, as_of: datetime, gaps: list[str]
    ) -> tuple[list[PriceBar], SourceDataRecord | None]:
        version = f"{MARKET_PAYLOAD_VERSION}:{self._history_period}"
        for record in await self._repository.newest(
            asset=asset,
            kind="daily_history",
            source=self._provider.name,
            payload_version=version,
            observed_at_most=as_of,
        ):
            bars = [PriceBar.model_validate(bar) for bar in record.payload["bars"]]
            if bars and history_is_fresh(bars[-1].day, as_of):
                return bars, record
        try:
            fetched = await self._provider.daily_history(
                asset, period=self._history_period
            )
        except MarketDataProviderError:
            gaps.append("Daily price history is unavailable from the provider.")
            return [], None
        # A bar counts only once its session has closed by as_of.
        bars = [bar for bar in fetched if session_close(bar.day) <= as_of]
        if not bars:
            gaps.append("No completed daily price bar exists by as_of.")
            return [], None
        record = SourceDataRecord(
            asset=asset,
            issuer_cik=None,
            source=self._provider.name,
            kind="daily_history",
            observed_at=session_close(bars[-1].day),
            retrieved_at=self._clock(),
            payload_version=version,
            source_version=None,
            payload={"bars": [bar.model_dump(mode="json") for bar in bars]},
        )
        await self._repository.append(record)
        if not history_is_fresh(bars[-1].day, as_of):
            gaps.append(
                f"Latest daily close is {bars[-1].day}, before the last session."
            )
        return bars, record

    async def _quote(
        self,
        asset: str,
        as_of: datetime,
        bars: list[PriceBar],
        history_record: SourceDataRecord | None,
        gaps: list[str],
    ) -> MarketQuote | None:
        if not is_market_open(as_of):
            if not bars or history_record is None:
                gaps.append("No closing price is available for as_of.")
                return None
            last = bars[-1]
            return self._market_quote(
                asset,
                price=last.close,
                price_as_of=session_close(last.day),
                basis="daily_close",
                retrieved_at=history_record.retrieved_at,
            )

        for record in await self._repository.newest(
            asset=asset,
            kind="quote",
            source=self._provider.name,
            payload_version=MARKET_PAYLOAD_VERSION,
            observed_at_most=as_of,
        ):
            if quote_is_fresh(record.observed_at, as_of, max_age=self._quote_max_age):
                return self._market_quote(
                    asset,
                    price=float(record.payload["price"]),
                    price_as_of=record.observed_at,
                    basis="intraday_minute",
                    retrieved_at=record.retrieved_at,
                )
        try:
            minutes = await self._provider.intraday_minutes(asset)
        except MarketDataProviderError:
            minutes = []
        # Use the last minute bar that had finished by as_of, never a later one.
        finished = [
            (start, close) for start, close in minutes if start + _MINUTE <= as_of
        ]
        if finished:
            started, price = finished[-1]
            observed_at = started + _MINUTE
            if quote_is_fresh(observed_at, as_of, max_age=self._quote_max_age):
                retrieved_at = self._clock()
                await self._repository.append(
                    SourceDataRecord(
                        asset=asset,
                        issuer_cik=None,
                        source=self._provider.name,
                        kind="quote",
                        observed_at=observed_at,
                        retrieved_at=retrieved_at,
                        payload_version=MARKET_PAYLOAD_VERSION,
                        source_version=None,
                        payload={"price": price},
                    )
                )
                return self._market_quote(
                    asset,
                    price=price,
                    price_as_of=observed_at,
                    basis="intraday_minute",
                    retrieved_at=retrieved_at,
                )
        if bars and history_record is not None:
            last = bars[-1]
            gaps.append(
                f"No intraday quote by as_of; using the previous close from {last.day}."
            )
            return self._market_quote(
                asset,
                price=last.close,
                price_as_of=session_close(last.day),
                basis="daily_close",
                retrieved_at=history_record.retrieved_at,
            )
        gaps.append("No market price is available for as_of.")
        return None

    async def next_earnings(
        self, asset: str, as_of: datetime, gaps: list[str]
    ) -> MarketCalendarEvidence | None:
        # Only rows observed by as_of: a replay of a past as_of must not see a
        # calendar fetched later, nor lose its own row behind later ones.
        for record in await self._repository.newest(
            asset=asset,
            kind="earnings_date",
            source=self._provider.name,
            payload_version=MARKET_PAYLOAD_VERSION,
            observed_at_most=as_of,
            limit=1,
        ):
            stored = _optional_date(record.payload.get("next_earnings_date"))
            if earnings_date_is_fresh(record.retrieved_at, stored, as_of):
                return self._earnings_evidence(asset, stored, record.observed_at)
        if as_of.astimezone(EASTERN).date() != self._clock().astimezone(EASTERN).date():
            gaps.append("Scheduled earnings dates have no historical view for as_of.")
            return None
        try:
            next_date = await self._provider.next_earnings_date(asset)
        except MarketDataProviderError:
            gaps.append("The next earnings date is unavailable from the provider.")
            return None
        retrieved_at = self._clock()
        await self._repository.append(
            SourceDataRecord(
                asset=asset,
                issuer_cik=None,
                source=self._provider.name,
                kind="earnings_date",
                observed_at=retrieved_at,
                retrieved_at=retrieved_at,
                payload_version=MARKET_PAYLOAD_VERSION,
                source_version=None,
                payload={
                    "next_earnings_date": next_date.isoformat() if next_date else None
                },
            )
        )
        if next_date is not None and next_date < as_of.astimezone(EASTERN).date():
            return None
        return self._earnings_evidence(asset, next_date, retrieved_at)

    def _earnings_evidence(
        self, asset: str, event_date: date | None, observed_at: datetime
    ) -> MarketCalendarEvidence | None:
        if event_date is None:
            return None
        return MarketCalendarEvidence(
            evidence_id=(
                f"calendar:{self._provider.name}:{asset}:earnings_date:{event_date}"
            ),
            url=f"https://finance.yahoo.com/quote/{asset}",
            retrieved_at=observed_at,
            provider=self._provider.name,
            event="earnings_date",
            event_date=event_date,
            observed_at=observed_at,
        )

    def _market_quote(
        self,
        asset: str,
        *,
        price: float,
        price_as_of: datetime,
        basis: Any,
        retrieved_at: datetime,
    ) -> MarketQuote:
        stamp = price_as_of.astimezone(UTC).isoformat()
        return MarketQuote(
            price=price,
            price_as_of=price_as_of,
            basis=basis,
            evidence=MarketPriceEvidence(
                evidence_id=f"price:{self._provider.name}:{asset}:{stamp}",
                url=f"https://finance.yahoo.com/quote/{asset}",
                retrieved_at=retrieved_at,
                provider=self._provider.name,
                price_as_of=price_as_of,
            ),
        )

    def _history_evidence(
        self, asset: str, bars: list[PriceBar], retrieved_at: datetime
    ) -> MarketPriceEvidence:
        return MarketPriceEvidence(
            evidence_id=(
                f"price-history:{self._provider.name}:{asset}:daily:"
                f"{bars[0].day}:{bars[-1].day}"
            ),
            url=f"https://finance.yahoo.com/quote/{asset}/history",
            retrieved_at=retrieved_at,
            provider=self._provider.name,
            price_as_of=session_close(bars[-1].day),
        )


class CompanyFactsTool:
    def __init__(
        self,
        client: SecEdgarClient,
        repository: SourceDataRepository,
        *,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._client = client
        self._repository = repository
        self._clock = clock

    async def prepare(
        self,
        *,
        asset: str,
        cik: str,
        as_of: datetime,
        available_accessions: set[str],
        latest_periodic_accession: str | None,
    ) -> PreparedFinancials:
        for record in await self._repository.newest(
            asset=asset,
            kind="company_facts",
            source="sec",
            payload_version=NORMALIZER_VERSION,
            source_version=latest_periodic_accession,
            limit=1,
        ):
            if company_facts_are_fresh(
                record.source_version, latest_periodic_accession
            ):
                return PreparedFinancials.model_validate(record.payload)

        payload = await self._client.company_facts(cik)
        retrieved_at = self._clock()
        financials = normalize_company_facts(
            payload,
            cik=cik,
            as_of=as_of,
            retrieved_at=retrieved_at,
            available_accessions=available_accessions,
            latest_periodic_accession=latest_periodic_accession,
        )
        await self._repository.append(
            SourceDataRecord(
                asset=asset,
                issuer_cik=cik,
                source="sec",
                kind="company_facts",
                observed_at=retrieved_at,
                retrieved_at=retrieved_at,
                payload_version=NORMALIZER_VERSION,
                source_version=latest_periodic_accession,
                payload=financials.model_dump(mode="json"),
            )
        )
        return financials


def _optional_date(value: Any) -> date | None:
    return date.fromisoformat(value) if isinstance(value, str) else None


class ExpectationsTool:
    """Reuse a fresh expectations snapshot, otherwise fetch and append one."""

    def __init__(
        self,
        provider: YFinanceExpectationsProvider,
        repository: SourceDataRepository,
        *,
        policy: ExpectationsPolicy,
        max_age: timedelta,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._provider = provider
        self._repository = repository
        self._policy = policy
        self._max_age = max_age
        self._clock = clock

    async def prepare(
        self,
        *,
        asset: str,
        as_of: datetime,
        filings: list[dict[str, Any]],
        market: PreparedMarketData | None,
        financials: PreparedFinancials | None,
    ) -> PreparedExpectations:
        snapshot = await self._snapshot(asset, as_of, market)
        return build_expectations(
            asset=asset,
            as_of=as_of,
            snapshot=snapshot,
            filings=filings,
            market=market,
            financials=financials,
            policy=self._policy,
        )

    async def _snapshot(
        self, asset: str, as_of: datetime, market: PreparedMarketData | None
    ) -> ExpectationsSnapshot | None:
        # Snapshots near as_of first, so later snapshots cannot crowd out the
        # one a replay of a past as_of was built from.
        for record in await self._repository.newest(
            asset=asset,
            kind="market_expectations",
            source=self._provider.name,
            payload_version=EXPECTATIONS_PAYLOAD_VERSION,
            observed_at_most=as_of + self._max_age,
        ):
            snapshot = ExpectationsSnapshot.model_validate(record.payload)
            if abs(as_of - snapshot.observed_at) <= self._max_age:
                return snapshot
        stored = [
            ExpectationsSnapshot.model_validate(record.payload)
            for record in await self._repository.newest(
                asset=asset,
                kind="market_expectations",
                source=self._provider.name,
                payload_version=EXPECTATIONS_PAYLOAD_VERSION,
                limit=1,
            )
        ]
        today = self._clock().astimezone(EASTERN).date()
        if as_of.astimezone(EASTERN).date() != today and stored:
            # A past as_of can still use target history from a later snapshot.
            return stored[0]
        next_earnings = market.next_earnings if market else None
        try:
            snapshot = await self._provider.snapshot(
                asset,
                earnings_after=next_earnings.event_date if next_earnings else None,
                reference_price=market.quote.price if market and market.quote else None,
            )
        except Exception:
            logger.exception("thesis.expectations.fetch_failed asset=%s", asset)
            return None
        await self._repository.append(
            SourceDataRecord(
                asset=asset,
                issuer_cik=None,
                source=self._provider.name,
                kind="market_expectations",
                observed_at=snapshot.observed_at,
                retrieved_at=snapshot.observed_at,
                payload_version=EXPECTATIONS_PAYLOAD_VERSION,
                source_version=None,
                payload=snapshot.model_dump(mode="json"),
            )
        )
        return snapshot
