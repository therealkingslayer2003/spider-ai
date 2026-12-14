"""Frozen source data: fetched once, stored with hashes, then only read.

Layout under the store root:

    sec/<cik>/submissions.json     issuer identity and every filing row
    sec/<cik>/company_facts.json   the raw SEC Company Facts payload
    prices/<ticker>.json           daily closes, dividends and splits
    manifest.json                  sha256 and fetch time per file

Re-running the backtest reads these files, so a rerun with another valuation
policy sees exactly the same inputs. Fetching again needs ``refresh=True``.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from app.domain.schemas.thesis_data import PriceBar, SecEntity
from app.market_data.sec_edgar_provider import SecEdgarClient
from app.market_data.yfinance_provider import YFinanceMarketHistoryProvider

# Far enough ahead that every filing published so far counts as available.
_EVERYTHING = datetime(2100, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class IssuerSource:
    entity: SecEntity
    filings: list[dict[str, Any]]
    company_facts: dict[str, Any]
    fetched_at: datetime


@dataclass(frozen=True)
class PriceSource:
    bars: list[PriceBar]
    splits: list[tuple[date, float]]
    fetched_at: datetime


class SourceStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    # --- reading (all the backtest itself does) -----------------------------

    def issuer(self, cik: str) -> IssuerSource:
        submissions = self._read(f"sec/{cik}/submissions.json")
        return IssuerSource(
            entity=SecEntity.model_validate(submissions["entity"]),
            filings=submissions["filings"],
            company_facts=self._read(f"sec/{cik}/company_facts.json")["payload"],
            fetched_at=datetime.fromisoformat(submissions["fetched_at"]),
        )

    def prices(self, ticker: str) -> PriceSource:
        data = self._read(f"prices/{ticker}.json")
        return PriceSource(
            bars=[PriceBar.model_validate(bar) for bar in data["bars"]],
            splits=[(date.fromisoformat(d), ratio) for d, ratio in data["splits"]],
            fetched_at=datetime.fromisoformat(data["fetched_at"]),
        )

    def has_issuer(self, cik: str) -> bool:
        return (self._root / f"sec/{cik}/company_facts.json").exists()

    def has_prices(self, ticker: str) -> bool:
        return (self._root / f"prices/{ticker}.json").exists()

    # --- freezing (network, once) -------------------------------------------

    async def freeze_issuer(self, sec: SecEdgarClient, cik: str) -> None:
        fetched_at = datetime.now(UTC)
        entity, filings = await sec.issuer_filings(cik, _EVERYTHING)
        facts = await sec.company_facts(cik)
        self._write(
            f"sec/{cik}/submissions.json",
            {
                "fetched_at": fetched_at.isoformat(),
                "entity": entity.model_dump(mode="json"),
                "filings": filings,
            },
        )
        self._write(
            f"sec/{cik}/company_facts.json",
            {"fetched_at": fetched_at.isoformat(), "payload": facts},
        )

    async def freeze_prices(
        self, market: YFinanceMarketHistoryProvider, ticker: str
    ) -> None:
        fetched_at = datetime.now(UTC)
        bars = await market.daily_history(ticker, period="max")
        splits = await market.split_history(ticker)
        self._write(
            f"prices/{ticker}.json",
            {
                "fetched_at": fetched_at.isoformat(),
                "bars": [bar.model_dump(mode="json") for bar in bars],
                "splits": [[d.isoformat(), ratio] for d, ratio in splits],
            },
        )

    def manifest(self) -> dict[str, Any]:
        path = self._root / "manifest.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def _read(self, relative: str) -> dict[str, Any]:
        path = self._root / relative
        if not path.exists():
            raise FileNotFoundError(
                f"{relative} is not frozen yet; run the backtest with --fetch."
            )
        return json.loads(path.read_text())

    def _write(self, relative: str, payload: dict[str, Any]) -> None:
        path = self._root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(payload, sort_keys=True).encode()
        path.write_bytes(raw)
        manifest = self.manifest()
        manifest[relative] = {
            "sha256": hashlib.sha256(raw).hexdigest(),
            "fetched_at": payload["fetched_at"],
        }
        (self._root / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True)
        )
