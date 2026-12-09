"""What the T3 model writes; code turns it into ``ThesisCatalyst`` items.

``disclosed_on`` is not drafted: code takes it from the cited filings.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.agents.asset_thesis.analysis import ExposureDraft
from app.domain.schemas.asset_thesis import Text, ValuationAssumptionId


class CatalystDraft(BaseModel):
    title: Text
    disclosed_event: Text
    event_date: date | None
    status: Literal["realized", "guided", "conditional"]
    direction: Literal["positive", "negative", "mixed", "unclear"]
    potential_business_impact: Text
    exposure: ExposureDraft
    linked_assumptions: list[ValuationAssumptionId]
    horizon: Text
    evidence_ids: list[Text]


class CatalystsDraft(BaseModel):
    catalysts: list[CatalystDraft] = Field(max_length=6)
