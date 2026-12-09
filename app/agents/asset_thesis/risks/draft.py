"""What the T4 model writes; code turns it into ``ThesisRisksAndInvalidation``."""

from pydantic import BaseModel, Field

from app.agents.asset_thesis.analysis import ExposureDraft
from app.domain.schemas.asset_thesis import Text, ThesisClaim, ValuationAssumptionId


class RiskDraft(BaseModel):
    observable_risk: Text
    open_question: Text
    affected_assumptions: list[ValuationAssumptionId]
    exposure: ExposureDraft
    reassessment_signals: list[Text] = Field(max_length=4)
    evidence_ids: list[Text]


class RisksDraft(BaseModel):
    """The final answer; used for the regeneration after an evidence request."""

    risks: list[RiskDraft] = Field(max_length=6)
    thesis_gaps: list[ThesisClaim] = Field(max_length=4)


class RisksWithRequestDraft(RisksDraft):
    """The first answer, which may ask for one more search."""

    evidence_request: Text | None = Field(
        description="One search question for missing evidence, or null."
    )
