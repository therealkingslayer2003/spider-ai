"""What the model fills in at each step; code turns drafts into the contract."""

from pydantic import BaseModel, Field

from app.domain.schemas.economic_thesis import (
    BusinessChange,
    BusinessOverview,
    EconomicCatalyst,
    EconomicRisk,
    Fact,
    Text,
    Uncertainty,
)


class OverviewDraft(BusinessOverview):
    how_it_makes_money: list[Fact] = Field(min_length=1, max_length=4)
    strength_reasons: list[Fact] = Field(min_length=1, max_length=4)


class ChangesDraft(BaseModel):
    changes: list[BusinessChange] = Field(min_length=1, max_length=4)


class CatalystsDraft(BaseModel):
    catalysts: list[EconomicCatalyst] = Field(max_length=4)


class PlanDraft(BaseModel):
    plan: Fact
    target: Text | None
    progress: Fact | None


class PlansDraft(BaseModel):
    plans: list[PlanDraft] = Field(max_length=4)


class RisksDraft(BaseModel):
    risks: list[EconomicRisk] = Field(min_length=1, max_length=5)


class WatchDraft(BaseModel):
    question: int = Field(ge=1, le=3)
    candidate: Text | None
    event: Text | None
    refs: list[Text]
    if_better: Text
    if_worse: Text


class ConclusionsDraft(BaseModel):
    in_short: list[Text] = Field(min_length=1, max_length=3)
    uncertainties: list[Uncertainty] = Field(min_length=1, max_length=3)
    watch: list[WatchDraft] = Field(min_length=1, max_length=3)
