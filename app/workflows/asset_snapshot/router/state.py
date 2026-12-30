from typing import TypedDict

from app.domain.schemas.asset_type import AssetType
from app.workflows.asset_snapshot.schemas import (
    AssetSnapshotEvidence,
    AssetSnapshotRequest,
    StockAssetSnapshot,
)


class AssetSnapshotRouterState(TypedDict, total=False):
    request: AssetSnapshotRequest
    selected_asset_type: AssetType
    validated_output: StockAssetSnapshot | None
    evidence: AssetSnapshotEvidence | None
    error: str | None
    research_artifact_id: int | None
