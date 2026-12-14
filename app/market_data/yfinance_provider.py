import asyncio
import logging
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import yfinance  # type: ignore[import-untyped]

from app.core.config import get_settings
from app.domain.schemas.asset_profile_context import AssetProfileContext
from app.domain.schemas.asset_snapshot import AssetType
from app.domain.schemas.company_fundamentals_context import (
    CompanyFundamentalsContext,
)
from app.domain.schemas.thesis_data import PriceBar
from app.market_data.providers import MarketDataProviderError

logger = logging.getLogger(__name__)
EASTERN = ZoneInfo("America/New_York")


class YFinanceCompanyProfileProvider:
    _SUPPORTED_TYPES = {AssetType.STOCK, AssetType.ETF}

    def __init__(
        self,
        ticker_factory: Callable[[str], Any] = yfinance.Ticker,
    ) -> None:
        self._ticker_factory = ticker_factory

    async def get_company_profile(
        self,
        asset: str,
        asset_type: AssetType,
    ) -> AssetProfileContext | None:
        settings = get_settings()

        if asset_type not in self._SUPPORTED_TYPES:
            if settings.app_log_flow_steps:
                logger.info(
                    "yfinance_provider.unsupported_asset_type asset=%s asset_type=%s",
                    asset,
                    asset_type.value,
                )
            return None

        normalized_asset = asset.upper()

        try:
            if settings.app_log_flow_steps:
                logger.info(
                    "yfinance_provider.fetch.start asset=%s asset_type=%s",
                    normalized_asset,
                    asset_type.value,
                )
            info = await asyncio.to_thread(self._fetch_info, normalized_asset)
        except Exception as exc:
            logger.exception(
                "yfinance_provider.fetch.failed asset=%s", normalized_asset
            )
            raise MarketDataProviderError(
                "Failed to fetch asset profile from yfinance"
            ) from exc

        profile = self._normalize_info(normalized_asset, asset_type, info)

        if profile is not None:
            if settings.app_log_flow_steps:
                logger.info(
                    "yfinance_provider.fetch.success asset=%s provider=%s",
                    normalized_asset,
                    profile.provider,
                )
        else:
            if settings.app_log_flow_steps:
                logger.info(
                    "yfinance_provider.fetch.no_useful_data asset=%s",
                    normalized_asset,
                )

        return profile

    async def get_fundamentals(
        self,
        asset_profile: AssetProfileContext | None = None,
    ) -> CompanyFundamentalsContext:
        if asset_profile is None:
            return self._empty_fundamentals("")

        asset = asset_profile.asset.upper()
        if (
            not asset
            or asset_profile.asset_type is not AssetType.STOCK
            or asset_profile.provider != "yfinance"
        ):
            return self._empty_fundamentals(asset)

        try:
            info = await asyncio.to_thread(self._fetch_info, asset)
        except Exception:
            logger.exception("yfinance_provider.fundamentals.failed asset=%s", asset)
            return self._empty_fundamentals(asset)

        return self._normalize_fundamentals(asset, info)

    async def get_asset_profile(
        self,
        asset: str,
        asset_type: AssetType,
    ) -> AssetProfileContext | None:
        return await self.get_company_profile(asset=asset, asset_type=asset_type)

    def _fetch_info(self, asset: str) -> Mapping[str, Any]:
        info = self._ticker_factory(asset).info
        return info if isinstance(info, Mapping) else {}

    def _normalize_info(
        self,
        asset: str,
        asset_type: AssetType,
        info: Mapping[str, Any],
    ) -> AssetProfileContext | None:
        useful_fields = {
            "longName",
            "shortName",
            "sector",
            "industry",
            "longBusinessSummary",
            "country",
        }

        if not any(self._clean_string(info.get(field)) for field in useful_fields):
            return None

        return AssetProfileContext(
            asset=asset,
            asset_type=asset_type,
            name=self._first_string(info, "longName", "shortName"),
            sector=self._clean_string(info.get("sector")),
            industry=self._clean_string(info.get("industry")),
            business_summary=self._clean_string(info.get("longBusinessSummary")),
            exchange=self._first_string(info, "exchange", "fullExchangeName"),
            currency=self._clean_string(info.get("currency")),
            country=self._clean_string(info.get("country")),
            website=self._clean_string(info.get("website")),
            provider="yfinance",
            fetched_at=datetime.now(UTC),
        )

    def _normalize_fundamentals(
        self,
        asset: str,
        info: Mapping[str, Any],
    ) -> CompanyFundamentalsContext:
        return CompanyFundamentalsContext(
            asset=asset,
            provider="yfinance",
            revenue=self._number(info.get("totalRevenue")),
            revenue_growth=self._number(info.get("revenueGrowth")),
            operating_margin=self._number(info.get("operatingMargins")),
            debt_to_equity_ratio=self._debt_to_equity_ratio(info.get("debtToEquity")),
            financial_currency=self._clean_string(info.get("financialCurrency")),
            last_fiscal_year_end=self._unix_date(info.get("lastFiscalYearEnd")),
            most_recent_quarter=self._unix_date(info.get("mostRecentQuarter")),
            fetched_at=datetime.now(UTC),
        )

    @staticmethod
    def _empty_fundamentals(asset: str) -> CompanyFundamentalsContext:
        return CompanyFundamentalsContext(asset=asset, provider="yfinance_unavailable")

    def _first_string(self, info: Mapping[str, Any], *keys: str) -> str | None:
        for key in keys:
            value = self._clean_string(info.get(key))
            if value is not None:
                return value
        return None

    @staticmethod
    def _clean_string(value: Any) -> str | None:
        if not isinstance(value, str):
            return None

        cleaned = value.strip()
        return cleaned or None

    @staticmethod
    def _number(value: Any) -> float | None:
        if isinstance(value, bool) or value is None:
            return None

        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _debt_to_equity_ratio(value: Any) -> float | None:
        raw_value = YFinanceCompanyProfileProvider._number(value)
        if raw_value is None:
            return None

        # Yahoo reports debtToEquity in percentage points: 209 means 2.09x.
        return raw_value / 100

    @staticmethod
    def _unix_date(value: Any) -> date | None:
        if isinstance(value, bool) or value is None:
            return None

        try:
            timestamp = float(value)
            if timestamp <= 0:
                return None
            return datetime.fromtimestamp(timestamp, tz=UTC).date()
        except (OSError, OverflowError, TypeError, ValueError):
            return None


class YFinanceMarketHistoryProvider:
    """Unadjusted daily closes with dividends, minute bars, and earnings dates."""

    name = "yfinance"

    def __init__(
        self,
        ticker_factory: Callable[[str], Any] = yfinance.Ticker,
    ) -> None:
        self._ticker_factory = ticker_factory

    async def daily_history(self, asset: str, *, period: str) -> list[PriceBar]:
        frame = await self._call(
            asset,
            lambda ticker: ticker.history(
                period=period, interval="1d", auto_adjust=False, actions=True
            ),
        )
        bars: list[PriceBar] = []
        for index, row in frame.iterrows():
            close = self._number(row.get("Close"))
            if close is None or close <= 0:
                continue
            dividend = self._number(row.get("Dividends")) or 0.0
            bars.append(
                PriceBar(day=_eastern_day(index), close=close, dividend=dividend)
            )
        return sorted(bars, key=lambda bar: bar.day)

    async def split_history(self, asset: str) -> list[tuple[date, float]]:
        """Stock splits as (US/Eastern day, ratio), oldest first; 10.0 = 10-for-1.

        ``daily_history`` closes are already adjusted for these splits.
        """
        series = await self._call(asset, lambda ticker: ticker.splits)
        splits: list[tuple[date, float]] = []
        for index, ratio in getattr(series, "items", lambda: [])():
            value = self._number(ratio)
            if value is not None and value > 0:
                splits.append((_eastern_day(index), value))
        return sorted(splits)

    async def intraday_minutes(self, asset: str) -> list[tuple[datetime, float]]:
        frame = await self._call(
            asset,
            lambda ticker: ticker.history(
                period="1d", interval="1m", auto_adjust=False, prepost=False
            ),
        )
        minutes: list[tuple[datetime, float]] = []
        for index, row in frame.iterrows():
            close = self._number(row.get("Close"))
            started = _aware(index)
            if close is not None and close > 0 and started is not None:
                minutes.append((started, close))
        return sorted(minutes)

    async def next_earnings_date(self, asset: str) -> date | None:
        calendar = await self._call(asset, lambda ticker: ticker.calendar)
        if not isinstance(calendar, Mapping):
            return None
        dates = calendar.get("Earnings Date")
        if not isinstance(dates, list | tuple):
            dates = [dates]
        parsed = [value for value in dates if isinstance(value, date)]
        return min(parsed, default=None)

    async def _call(self, asset: str, fetch: Callable[[Any], Any]) -> Any:
        symbol = asset.upper()
        try:
            return await asyncio.to_thread(lambda: fetch(self._ticker_factory(symbol)))
        except Exception as exc:
            logger.exception("yfinance_market.fetch.failed asset=%s", symbol)
            raise MarketDataProviderError(
                "Failed to fetch market history from yfinance"
            ) from exc

    @staticmethod
    def _number(value: Any) -> float | None:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if number == number else None


def _aware(value: Any) -> datetime | None:
    to_pydatetime = getattr(value, "to_pydatetime", None)
    moment = to_pydatetime() if callable(to_pydatetime) else value
    if not isinstance(moment, datetime) or moment.utcoffset() is None:
        return None
    return moment


def _eastern_day(value: Any) -> date:
    moment = _aware(value)
    if moment is None:
        return value.date() if isinstance(value, datetime) else value
    return moment.astimezone(EASTERN).date()
