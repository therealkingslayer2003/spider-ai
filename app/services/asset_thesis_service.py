import logging

from app.agents.asset_thesis.runner import AssetThesisGraphRunner
from app.core.exceptions import ServiceError
from app.domain.schemas.asset_thesis import AssetThesisRequest, StockAssetThesis
from app.services.thesis_artifact_persistence_service import (
    ThesisArtifactPersistenceService,
)

logger = logging.getLogger(__name__)


class AssetThesisService:
    """Runs the Thesis graph, then saves the validated thesis.

    The graph ends at the validated response; persistence is the service's
    job, as in Snapshot, so graph nodes never touch the database.
    """

    def __init__(
        self,
        graph_runner: AssetThesisGraphRunner,
        persistence_service: ThesisArtifactPersistenceService | None = None,
    ) -> None:
        self.graph_runner = graph_runner
        self._persistence_service = persistence_service

    async def get_thesis(self, request: AssetThesisRequest) -> StockAssetThesis:
        if self._persistence_service is None:
            logger.warning(
                "asset_thesis.persistence_service_unavailable asset=%s", request.asset
            )
            return await self.graph_runner.run(request)

        result = await self.graph_runner.run_result(request)
        try:
            await self._persistence_service.persist(result)
        except Exception as exc:
            logger.exception(
                "asset_thesis.persistence_failed asset=%s research_id=%s",
                result.thesis.asset,
                result.research_id,
            )
            raise ServiceError(
                "Asset thesis persistence failed. Please try again."
            ) from exc
        return result.thesis
