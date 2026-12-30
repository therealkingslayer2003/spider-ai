import logging

from app.core.exceptions import ServiceError
from app.domain.schemas.asset_thesis import AssetThesisRequest, StockAssetThesis
from app.workflows.asset_thesis.runner import AssetThesisGraphRunner

logger = logging.getLogger(__name__)


class AssetThesisService:
    """Runs the Thesis graph and returns a thesis only once it is saved.

    The graph validates and persists the artifact; the service checks that
    both happened and owns the user-facing error.
    """

    def __init__(self, graph_runner: AssetThesisGraphRunner) -> None:
        self.graph_runner = graph_runner

    async def get_thesis(self, request: AssetThesisRequest) -> StockAssetThesis:
        result = await self.graph_runner.run_result(request)
        if result.research_artifact_id is None:
            logger.error(
                "asset_thesis.not_persisted asset=%s research_id=%s",
                result.thesis.asset,
                result.research_id,
            )
            raise ServiceError("Asset thesis persistence failed. Please try again.")
        return result.thesis
