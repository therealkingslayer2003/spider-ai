"""Small results for the interface tests, and a stand-in for the services."""

import asyncio
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

from app.cli.app import Session
from app.cli.models import Feature, LocalModel
from app.core.progress import report_step
from app.domain.schemas.asset_type import AssetType
from app.workflows.asset_snapshot.schemas import (
    PeerRelationship,
    StockAssetSnapshot,
    StructuralDriver,
    StructuralRisk,
)
from app.workflows.sec_analyst.analyst import CompanyAnswer
from app.workflows.sec_analyst.schemas import AnswerFact, AnswerSource, SecAnswer

SNAPSHOT = StockAssetSnapshot(
    asset="TEST",
    asset_type=AssetType.STOCK,
    summary="Test Inc sells [test] equipment to laboratories.",
    business_or_asset_profile="It earns most of its revenue from service contracts.",
    market_context="Laboratories replace equipment every five to seven years.",
    structural_drivers=[
        StructuralDriver(
            title="Installed base",
            explanation="Each instrument sold brings years of service revenue.",
            materiality="high",
        )
    ],
    structural_risks=[
        StructuralRisk(
            title="Public funding",
            explanation="Universities buy less when research budgets shrink.",
            materiality="medium",
            related_entities=["PEER"],
        )
    ],
    peer_landscape=[
        PeerRelationship(
            ticker="PEER",
            name="Peer Corp",
            peer_type="direct_competitor",
            relationship_area="Laboratory instruments",
            why_relevant="It bids for the same university contracts.",
        )
    ],
    data_scope="profile_with_peers",
)

ANSWER = CompanyAnswer(
    "Test Inc",
    SecAnswer(
        status="partial_evidence",
        facts=[AnswerFact(text="Revenue grew 12% to $4.1 billion.", sources=[1, 2])],
        reading="Service contracts carried the growth.",
        missing="The filings do not split growth by country.",
        sources=[
            AnswerSource(
                number=1,
                form="10-Q",
                exhibit=None,
                filed=date(2026, 11, 5),
                section="Item 2. Results",
                url="https://www.sec.gov/test-10q.htm",
                excerpt="Revenue grew 12%",
            ),
            AnswerSource(
                number=2,
                form="8-K",
                exhibit="EX-99.1",
                filed=date(2026, 11, 4),
                section=None,
                url="https://www.sec.gov/test-ex99.htm",
                excerpt="$4.1 billion",
            ),
        ],
    ),
)


MODELS = [
    LocalModel("filings:20b", 13.8, thinks=True),
    LocalModel("plain:latest", 4.0, thinks=False),
    LocalModel("snapshot:14b", 9.3, thinks=True),
]


class FakeResearch:
    def __init__(
        self,
        *,
        error: Exception | None = None,
        hold: bool = False,
        snapshot: StockAssetSnapshot = SNAPSHOT,
    ) -> None:
        self._snapshot = snapshot
        self.calls: list[tuple[str, ...]] = []
        self.started = self.closed = False
        self._error = error
        self._release = asyncio.Event()
        if not hold:
            self._release.set()

    async def start(self) -> None:
        self.started = True

    async def snapshot(self, asset: str) -> StockAssetSnapshot:
        self.calls.append(("snapshot", asset))
        await self._work()
        return self._snapshot

    async def ask(self, question: str, ticker: str) -> CompanyAnswer | None:
        self.calls.append(("ask", question, ticker))
        await self._work()
        return None if ticker == "NOPE" else ANSWER

    async def models(self) -> list[LocalModel]:
        if self._error is not None:
            raise self._error
        return MODELS

    async def use_model(self, feature: Feature, model: LocalModel) -> None:
        self.calls.append(("model", feature, model.name))

    async def close(self) -> None:
        self.closed = True

    async def _work(self) -> None:
        report_step("Checking the latest SEC filings")
        report_step("Writing the answer")
        await self._release.wait()
        if self._error is not None:
            raise self._error


def session(
    env_file: Path = Path("/nonexistent/.env"),
    folder: Path = Path("/work"),
    trusted=None,
) -> Session:
    """A session in a folder that is trusted unless a test brings its own list."""
    return Session(
        env_file=env_file,
        folder=folder,
        trusted=trusted or MagicMock(trusts=lambda _: True),
        snapshot_model="snapshot:14b",
        filings_model="filings:20b",
    )
