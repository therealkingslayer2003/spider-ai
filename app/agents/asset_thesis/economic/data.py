"""Source tools of the economic thesis: financial history and peers.

Records are stored append-only, like every other source, so a replay of the same
``as_of`` reads the same figures.
"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from app.domain.schemas.asset_profile_context import AssetProfileContext
from app.domain.schemas.asset_snapshot import AssetType
from app.domain.schemas.economic_data import FinancialHistory, PeerFigures
from app.infrastructure.db.source_data_repository import (
    SourceDataRecord,
    SourceDataRepository,
)
from app.market_data.providers import CompanyPeersProvider
from app.market_data.sec_edgar_provider import SecEdgarClient
from app.market_data.sec_financial_history import (
    HISTORY_VERSION,
    build_financial_history,
)

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class FinancialHistoryTool:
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
        available_accessions: set[str] | None,
        source_version: str,
    ) -> FinancialHistory:
        """``source_version`` names the latest filing, or the day for a peer."""
        for record in await self._repository.newest(
            asset=asset,
            kind="company_facts",
            source="sec",
            payload_version=HISTORY_VERSION,
            source_version=source_version,
            limit=1,
        ):
            return FinancialHistory.model_validate(record.payload)
        payload: dict[str, Any] = await self._client.company_facts(cik)
        now = self._clock()
        history = build_financial_history(
            payload,
            cik=cik,
            as_of=as_of,
            retrieved_at=now,
            available_accessions=available_accessions,
            latest_accession=source_version,
        )
        await self._repository.append(
            SourceDataRecord(
                asset=asset,
                issuer_cik=cik,
                source="sec",
                kind="company_facts",
                observed_at=now,
                retrieved_at=now,
                payload_version=HISTORY_VERSION,
                source_version=source_version,
                payload=history.model_dump(mode="json"),
            )
        )
        return history


class PeersTool:
    """Peer names from the provider, peer figures from the SEC."""

    def __init__(
        self,
        provider: CompanyPeersProvider | None,
        client: SecEdgarClient,
        history: FinancialHistoryTool,
        *,
        max_candidates: int,
        max_peers: int,
    ) -> None:
        self._provider = provider
        self._client = client
        self._history = history
        self._max_candidates = max_candidates
        self._max_peers = max_peers

    async def prepare(
        self, asset: str, as_of: datetime, profit_measure: str, gaps: list[str]
    ) -> list[PeerFigures]:
        """Never fails a thesis: without peers it only says so."""
        try:
            names = await self._names(asset)
        except Exception:
            logger.warning("thesis.peers.names_failed asset=%s", asset, exc_info=True)
            names = []
        peers: list[PeerFigures] = []
        for ticker, name in names[: self._max_candidates]:
            try:
                peer = await self._figures(ticker, name, as_of, profit_measure)
            except Exception:
                logger.warning("thesis.peers.failed peer=%s", ticker, exc_info=True)
                continue
            if peer is not None:
                peers.append(peer)
        if not peers:
            gaps.append("No peer with comparable SEC figures was found.")
        peers.sort(key=lambda p: p.revenue, reverse=True)
        return peers[: self._max_peers]

    async def _names(self, asset: str) -> list[tuple[str, str]]:
        if self._provider is None:
            return []
        context = await self._provider.get_company_peers(
            AssetProfileContext(
                asset=asset,
                asset_type=AssetType.STOCK,
                name=None,
                sector=None,
                industry=None,
                business_summary=None,
                exchange=None,
                currency=None,
                country=None,
            )
        )
        return [
            (p.ticker.upper(), p.name or p.ticker.upper())
            for p in context.peers
            if p.ticker and p.ticker.upper() != asset
        ]

    async def _figures(
        self, ticker: str, name: str, as_of: datetime, profit_measure: str
    ) -> PeerFigures | None:
        cik = await self._client.resolve_cik(ticker)
        if cik is None:
            return None
        history = await self._history.prepare(
            asset=ticker,
            cik=cik,
            as_of=as_of,
            available_accessions=None,
            source_version=f"peer-{as_of.date()}",
        )
        return peer_figures(ticker, name, history, profit_measure, as_of)


def peer_figures(
    ticker: str,
    name: str,
    history: FinancialHistory,
    profit_measure: str,
    as_of: datetime,
) -> PeerFigures | None:
    """The last four quarters, on one accounting basis, or nothing."""
    revenue = history.series("revenue", "quarter")
    profit = history.series(profit_measure, "quarter")
    latest, before = revenue[:4], revenue[4:8]
    if len(latest) < 4 or len({f.old_basis for f in latest}) > 1:
        return None
    if (as_of.date() - latest[0].end).days > 200:
        return None
    total = sum(f.value for f in latest)
    earned = [p for f in latest for p in profit if p.end == f.end and not p.old_basis]
    if total <= 0 or len(earned) < 4:
        return None
    growth = None
    if len(before) == 4 and all(b.old_basis == latest[0].old_basis for b in before):
        base = sum(f.value for f in before)
        growth = total / base - 1 if base > 0 else None
    used = {e for f in [*latest, *before, *earned] for e in f.evidence_ids}
    return PeerFigures(
        ticker=ticker,
        name=name,
        period_end=latest[0].end,
        revenue=total,
        revenue_growth=growth,
        profit_margin=sum(p.value for p in earned) / total,
        evidence=[r for r in history.evidence if r.evidence_id in used],
    )
