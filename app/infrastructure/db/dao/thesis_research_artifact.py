import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.schemas.asset_thesis import StockAssetThesis
from app.infrastructure.db.models import (
    ResearchArtifactModel,
    ThesisResearchArtifactModel,
)


@dataclass(frozen=True)
class ThesisArtifactRecord:
    research_artifact_id: int
    research_id: str
    created_at: datetime
    data_as_of: datetime | None
    model: str | None
    corpus_id: str | None
    valuation_policy_version: str
    prompt_versions: dict[str, str]
    dropped_claims: list[str]
    thesis: StockAssetThesis


class ThesisResearchArtifactDao:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        research_artifact_id: int,
        *,
        research_id: str,
        corpus_id: str | None,
        valuation_policy_version: str,
        prompt_versions: Mapping[str, str],
        dropped_claims: list[str],
        thesis: StockAssetThesis,
    ) -> ThesisResearchArtifactModel:
        model = ThesisResearchArtifactModel(
            research_artifact_id=research_artifact_id,
            research_id=research_id,
            corpus_id=corpus_id,
            valuation_policy_version=valuation_policy_version,
            prompt_versions_json=json.dumps(dict(prompt_versions), sort_keys=True),
            dropped_claims_json=json.dumps(dropped_claims),
            output_json=thesis.model_dump_json(),
        )
        self._session.add(model)
        await self._session.flush()
        return model

    async def get_by_research_id(self, research_id: str) -> ThesisArtifactRecord | None:
        result = await self._session.execute(
            select(ThesisResearchArtifactModel, ResearchArtifactModel)
            .join(
                ResearchArtifactModel,
                ResearchArtifactModel.id
                == ThesisResearchArtifactModel.research_artifact_id,
            )
            .where(ThesisResearchArtifactModel.research_id == research_id)
        )
        row = result.one_or_none()
        if row is None:
            return None
        thesis_model, artifact = row
        return ThesisArtifactRecord(
            research_artifact_id=artifact.id,
            research_id=thesis_model.research_id,
            created_at=artifact.created_at,
            data_as_of=artifact.data_as_of,
            model=artifact.model,
            corpus_id=thesis_model.corpus_id,
            valuation_policy_version=thesis_model.valuation_policy_version,
            prompt_versions=json.loads(thesis_model.prompt_versions_json),
            dropped_claims=json.loads(thesis_model.dropped_claims_json),
            thesis=StockAssetThesis.model_validate_json(thesis_model.output_json),
        )
