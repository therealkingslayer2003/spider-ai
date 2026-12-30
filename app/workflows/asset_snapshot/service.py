import logging

from app.core.exceptions import ServiceError
from app.workflows.asset_snapshot.runner import AssetSnapshotGraphRunner
from app.workflows.asset_snapshot.schemas import (
    AssetSnapshotRequest,
    StockAssetSnapshot,
)

logger = logging.getLogger(__name__)


class AssetSnapshotService:
    """Runs the snapshot graph and returns a snapshot only once it is saved.

    The graph validates and persists the artifact; the service checks that
    both happened and owns the user-facing error.
    """

    def __init__(self, graph_runner: AssetSnapshotGraphRunner) -> None:
        self.graph_runner = graph_runner

    async def get_snapshot(self, request: AssetSnapshotRequest) -> StockAssetSnapshot:
        result = await self.graph_runner.run_result(request)
        if result.research_artifact_id is None:
            logger.error("asset_snapshot.not_persisted asset=%s", result.snapshot.asset)
            raise ServiceError("Asset snapshot persistence failed. Please try again.")
        return result.snapshot
