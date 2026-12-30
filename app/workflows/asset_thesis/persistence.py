import logging
from collections.abc import Mapping
from datetime import datetime

from app.domain.schemas.asset_thesis import StockAssetThesis
from app.infrastructure.db.dao import (
    AssetDao,
    AssetTypeDao,
    ResearchArtifactDao,
    ThesisResearchArtifactDao,
)
from app.infrastructure.db.database import Database

logger = logging.getLogger(__name__)


class ThesisArtifactPersistenceService:
    """Saves one validated thesis and the versions that produced it."""

    def __init__(
        self,
        database: Database,
        *,
        model: str,
        prompt_versions: Mapping[str, str],
        valuation_policy_version: str,
    ) -> None:
        self._database = database
        self._model = model
        self._prompt_versions = dict(prompt_versions)
        self._valuation_policy_version = valuation_policy_version

    async def persist(
        self,
        thesis: StockAssetThesis,
        *,
        research_id: str,
        as_of: datetime,
        corpus_id: str | None,
        dropped_claims: list[str],
    ) -> int:
        await self._database.initialize()
        async with self._database.session_factory() as session:
            async with session.begin():
                asset_type = await AssetTypeDao(session).get_or_create(
                    thesis.asset_type.value
                )
                asset = await AssetDao(session).get_or_create(
                    asset_type.id, thesis.asset
                )
                # Stage prompt versions live in the thesis row; the shared
                # column holds one version and stays empty for Thesis.
                artifact = await ResearchArtifactDao(session).create(
                    asset.id, data_as_of=as_of, model=self._model
                )
                await ThesisResearchArtifactDao(session).create(
                    artifact.id,
                    research_id=research_id,
                    corpus_id=corpus_id,
                    valuation_policy_version=self._valuation_policy_version,
                    prompt_versions=self._prompt_versions,
                    dropped_claims=dropped_claims,
                    thesis=thesis,
                )
        logger.info(
            "thesis_artifact.persisted research_artifact_id=%s asset=%s research_id=%s",
            artifact.id,
            thesis.asset,
            research_id,
        )
        return artifact.id
