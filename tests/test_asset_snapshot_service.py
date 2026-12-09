from unittest.mock import AsyncMock

import pytest

from app.core.exceptions import ServiceError
from app.domain.schemas.asset_snapshot import (
    AssetSnapshotRequest,
    AssetType,
    PeerRelationship,
    StockAssetSnapshot,
    StructuralDriver,
    StructuralRisk,
)
from app.domain.schemas.asset_snapshot_evidence import (
    AssetSnapshotEvidence,
    AssetSnapshotRunResult,
)
from app.services.asset_snapshot_service import AssetSnapshotService


@pytest.fixture
def mock_graph_runner() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def snapshot_request() -> AssetSnapshotRequest:
    return AssetSnapshotRequest(asset="NVDA", asset_type=AssetType.STOCK)


@pytest.fixture
def snapshot() -> StockAssetSnapshot:
    return StockAssetSnapshot(
        asset="NVDA",
        asset_type=AssetType.STOCK,
        summary="NVDA is a GPU manufacturer.",
        market_context="Semiconductor sector.",
        business_or_asset_profile="Designs GPUs for gaming and AI.",
        peer_landscape=[
            PeerRelationship(
                ticker="AMD",
                name="Advanced Micro Devices",
                peer_type="direct_competitor",
                relationship_area="AI accelerators",
                why_relevant="AMD competes in GPUs, pressuring pricing and share.",
            )
        ],
        structural_drivers=[
            StructuralDriver(
                title="AI demand",
                explanation="AI workloads support GPU demand.",
                materiality="high",
            )
        ],
        structural_risks=[
            StructuralRisk(
                title="Supply chain concentration",
                explanation="Foundry constraints can affect availability.",
                materiality="high",
                related_entities=["AMD"],
            )
        ],
        data_scope="profile_with_peers_and_financial_signals",
    )


def _result(snapshot: StockAssetSnapshot, artifact_id: int | None):
    return AssetSnapshotRunResult(
        snapshot=snapshot,
        evidence=AssetSnapshotEvidence(data_scope=snapshot.data_scope),
        research_artifact_id=artifact_id,
    )


@pytest.mark.asyncio
async def test_get_snapshot_returns_the_saved_graph_result(
    mock_graph_runner: AsyncMock,
    snapshot_request: AssetSnapshotRequest,
    snapshot: StockAssetSnapshot,
) -> None:
    mock_graph_runner.run_result.return_value = _result(snapshot, 7)
    service = AssetSnapshotService(graph_runner=mock_graph_runner)

    result = await service.get_snapshot(snapshot_request)

    mock_graph_runner.run_result.assert_awaited_once_with(snapshot_request)
    assert result is snapshot


@pytest.mark.asyncio
async def test_get_snapshot_refuses_a_result_that_was_not_saved(
    mock_graph_runner: AsyncMock,
    snapshot_request: AssetSnapshotRequest,
    snapshot: StockAssetSnapshot,
) -> None:
    mock_graph_runner.run_result.return_value = _result(snapshot, None)
    service = AssetSnapshotService(graph_runner=mock_graph_runner)

    with pytest.raises(ServiceError, match="persistence failed"):
        await service.get_snapshot(snapshot_request)


@pytest.mark.asyncio
async def test_get_snapshot_propagates_runner_exception(
    mock_graph_runner: AsyncMock,
    snapshot_request: AssetSnapshotRequest,
) -> None:
    mock_graph_runner.run_result.side_effect = RuntimeError("graph failed")
    service = AssetSnapshotService(graph_runner=mock_graph_runner)

    with pytest.raises(RuntimeError, match="graph failed"):
        await service.get_snapshot(snapshot_request)
