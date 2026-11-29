from datetime import date, datetime
from typing import Protocol

from app.domain.schemas.asset_profile_context import AssetProfileContext
from app.domain.schemas.asset_snapshot import AssetType
from app.domain.schemas.company_fundamentals_context import (
    CompanyFundamentalsContext,
)
from app.domain.schemas.company_peer_context import CompanyPeersContext
from app.domain.schemas.thesis_data import PriceBar


class CompanyProfileProvider(Protocol):
    async def get_company_profile(
        self,
        asset: str,
        asset_type: AssetType,
    ) -> AssetProfileContext | None: ...


class CompanyPeersProvider(Protocol):
    async def get_company_peers(
        self,
        asset_profile: AssetProfileContext | None = None,
    ) -> CompanyPeersContext: ...


class FundamentalsProvider(Protocol):
    async def get_fundamentals(
        self,
        asset_profile: AssetProfileContext | None = None,
    ) -> CompanyFundamentalsContext: ...


class MarketHistoryProvider(Protocol):
    """Price history from one market data source, normalized to US/Eastern days."""

    @property
    def name(self) -> str: ...

    async def daily_history(self, asset: str, *, period: str) -> list[PriceBar]: ...

    async def intraday_minutes(self, asset: str) -> list[tuple[datetime, float]]:
        """Today's one-minute bars as (bar start, close), oldest first."""
        ...

    async def next_earnings_date(self, asset: str) -> date | None: ...


class MarketDataProviderError(Exception):
    """Raised when a market data provider fails in a controlled way."""
