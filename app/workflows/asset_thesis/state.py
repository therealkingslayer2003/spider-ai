import operator
from datetime import datetime
from typing import Annotated, Literal, Self, TypedDict

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.core.exceptions import ServiceError
from app.domain.schemas.asset_thesis import (
    AssetThesisRequest,
    ConsensusFigure,
    GuidanceItem,
    PositionMetric,
    ShortThesisOverview,
    StockAssetThesis,
    ThesisAssetOverview,
    ThesisCatalyst,
    ThesisCurrentPosition,
    ThesisDataCoverage,
    ThesisEvidence,
    ThesisMarketExpectations,
    ThesisRisksAndInvalidation,
)
from app.domain.schemas.sec_entity import SecEntity
from app.domain.schemas.thesis_data import (
    PreparedExpectations,
    PreparedFilingCorpus,
    PreparedFinancials,
    PreparedMarketData,
)
from app.workflows.asset_snapshot.schemas import StockAssetSnapshot

ReferenceText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def merge_evidence(
    current: list[ThesisEvidence] | None, update: list[ThesisEvidence] | None
) -> list[ThesisEvidence]:
    """Reducer for evidence written by parallel branches, keyed by evidence ID."""
    merged = {source.evidence_id: source for source in current or []}
    for source in update or []:
        existing = merged.get(source.evidence_id)
        if existing is not None and existing != source:
            raise ServiceError(
                f"Conflicting evidence records for ID {source.evidence_id}."
            )
        merged[source.evidence_id] = source
    return list(merged.values())


class PreparedThesisData(BaseModel):
    """Bounded parent-facing result of the data preparation subgraph."""

    entity: SecEntity | None
    filings_index: PreparedFilingCorpus | None
    financials: PreparedFinancials | None
    market_data: PreparedMarketData | None
    expectations: PreparedExpectations | None = None
    coverage: ThesisDataCoverage
    data_gaps: list[ReferenceText] = Field(default_factory=list)
    valuation_eligibility: Literal["eligible", "not_eligible"] = Field(
        description="Ineligible companies continue without valuation."
    )
    ineligibility_reason: ReferenceText | None = None

    @model_validator(mode="after")
    def explain_ineligibility(self) -> Self:
        if (self.valuation_eligibility == "not_eligible") != (
            self.ineligibility_reason is not None
        ):
            raise ValueError(
                "Provide ineligibility_reason exactly when valuation is not eligible."
            )
        return self


class PositionMetrics(BaseModel):
    """The code half of ``ThesisCurrentPosition``; T5 adds the summaries."""

    business_health: list[PositionMetric]
    expectations: list[PositionMetric]
    recent_changes: list[PositionMetric]
    price_context: list[PositionMetric]

    def readings(self) -> dict[str, list[PositionMetric]]:
        return {
            "business_health": self.business_health,
            "expectations": self.expectations,
            "recent_changes": self.recent_changes,
            "price_context": self.price_context,
        }

    def ratio_percentages(self) -> list[float]:
        """Ratio metrics as percentages, for the numeric guard."""
        return [
            metric.value * 100
            for metrics in self.readings().values()
            for metric in metrics
            if metric.unit in ("ratio", "rate_difference") and metric.value is not None
        ]


class ThesisState(TypedDict, total=False):
    """Per-execution parent state; nodes update only their own fields."""

    request: AssetThesisRequest
    asset: str
    research_id: str
    as_of: datetime
    prepared_data: PreparedThesisData
    evidence: Annotated[list[ThesisEvidence], merge_evidence]
    asset_overview: ThesisAssetOverview
    consensus: list[ConsensusFigure]
    guidance: list[GuidanceItem]
    market_expectations: ThesisMarketExpectations
    position_metrics: PositionMetrics
    current_position: ThesisCurrentPosition
    current_catalysts: list[ThesisCatalyst]
    thesis_risks_and_invalidation: ThesisRisksAndInvalidation
    dropped_claims: Annotated[list[str], operator.add]
    short_thesis_overview: ShortThesisOverview
    final_response: StockAssetThesis | None
    research_artifact_id: int | None
    error: str | None


class ThesisDataPreparationState(TypedDict, total=False):
    asset: str
    research_id: str
    as_of: datetime
    prepared_data: PreparedThesisData
    evidence: list[ThesisEvidence]


class ThesisAssetOverviewState(TypedDict, total=False):
    asset: str
    research_id: str
    as_of: datetime
    prepared_data: PreparedThesisData
    snapshot_context: StockAssetSnapshot
    result: ThesisAssetOverview
    evidence: list[ThesisEvidence]
    dropped_claims: list[str]


class ThesisCatalystsState(TypedDict, total=False):
    asset: str
    research_id: str
    as_of: datetime
    prepared_data: PreparedThesisData
    asset_overview: ThesisAssetOverview
    consensus: list[ConsensusFigure]
    guidance: list[GuidanceItem]
    result: list[ThesisCatalyst]
    evidence: list[ThesisEvidence]
    dropped_claims: list[str]


class ThesisRisksState(TypedDict, total=False):
    asset: str
    research_id: str
    as_of: datetime
    prepared_data: PreparedThesisData
    asset_overview: ThesisAssetOverview
    consensus: list[ConsensusFigure]
    guidance: list[GuidanceItem]
    result: ThesisRisksAndInvalidation
    evidence: list[ThesisEvidence]
    dropped_claims: list[str]
