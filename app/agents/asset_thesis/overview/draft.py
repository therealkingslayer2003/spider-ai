"""What the T1 model writes; code turns it into ``ThesisAssetOverview``."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, FiniteFloat

from app.domain.schemas.asset_thesis import StanceItemId, Text, ThesisClaim


class BusinessLineDraft(BaseModel):
    """A disclosed segment or revenue category, copied as printed."""

    business_line: Text
    breakdown: Text = Field(
        description="The table dimension the line belongs to, e.g. category, region."
    )
    reported_amount: FiniteFloat | None = Field(
        description="The number exactly as printed in the excerpt, not converted."
    )
    scale: Literal["units", "thousands", "millions", "billions"] | None = Field(
        description="The scale printed with the amount, e.g. 'in millions'."
    )
    period_end: date | None
    period_months: Literal[3, 6, 9, 12] | None
    note: Text | None = Field(
        default=None, description="Why no amount is available, when it is not."
    )
    evidence_ids: list[Text]


class HypothesisDraft(BaseModel):
    """Facts come first, so the inference is drawn from them."""

    observed_facts: list[ThesisClaim] = Field(max_length=3)
    statement: ThesisClaim
    affected_items: list[StanceItemId] = Field(min_length=1)
    strongest_alternative_explanation: ThesisClaim
    status: Literal["supported", "untested"]


class AssetOverviewDraft(BaseModel):
    business_description: ThesisClaim
    main_economic_drivers: list[ThesisClaim] = Field(max_length=5)
    historical_financial_context: list[ThesisClaim] = Field(max_length=5)
    business_lines: list[BusinessLineDraft] = Field(max_length=12)
    working_hypothesis: HypothesisDraft
