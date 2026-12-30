"""T6: build and validate the public ``StockAssetThesis`` in code.

Sources and evidence are the merged run evidence filtered to the IDs the
final sections cite. Every section was validated on its own, so a validation
failure here is a pipeline bug: it raises ``ServiceError`` with no LLM retry.
"""

import logging
from datetime import datetime

from pydantic import ValidationError

from app.core.exceptions import ServiceError
from app.domain.schemas.asset_thesis import (
    ShortThesisOverview,
    StockAssetThesis,
    ThesisAssetOverview,
    ThesisCatalyst,
    ThesisCurrentPosition,
    ThesisEvidence,
    ThesisMarketExpectations,
    ThesisRisksAndInvalidation,
    referenced_evidence_ids,
)
from app.workflows.asset_thesis.state import PreparedThesisData

logger = logging.getLogger(__name__)


def assemble_thesis(
    *,
    asset: str,
    as_of: datetime,
    prepared: PreparedThesisData,
    current_position: ThesisCurrentPosition,
    short_thesis_overview: ShortThesisOverview,
    asset_overview: ThesisAssetOverview,
    market_expectations: ThesisMarketExpectations,
    catalysts: list[ThesisCatalyst],
    risks: ThesisRisksAndInvalidation,
    evidence: list[ThesisEvidence],
) -> StockAssetThesis:
    sections = {
        "data_coverage": prepared.coverage,
        "current_position": current_position,
        "short_thesis_overview": short_thesis_overview,
        "asset_overview": asset_overview,
        "market_expectations": market_expectations,
        "current_catalysts": catalysts,
        "thesis_risks_and_invalidation": risks,
    }
    cited = referenced_evidence_ids(list(sections.values()))
    entity = prepared.entity
    try:
        return StockAssetThesis(
            asset=asset,
            company_name=entity.name if entity else asset,
            cik=entity.cik if entity else None,
            researched_at=as_of,
            **sections,
            sources_and_evidence=[
                record for record in evidence if record.evidence_id in cited
            ],
        )
    except ValidationError as exc:
        logger.error("thesis.assembly.invalid asset=%s error=%s", asset, exc)
        raise ServiceError("Thesis assembly failed validation.") from exc
