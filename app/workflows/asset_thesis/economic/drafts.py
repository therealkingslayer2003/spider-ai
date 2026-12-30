"""What the model fills in at each step; code turns drafts into the contract."""

from typing import Literal

from pydantic import BaseModel, Field

from app.domain.schemas.economic_thesis import (
    BusinessChange,
    BusinessOverview,
    EconomicCatalyst,
    EconomicRisk,
    Fact,
    Text,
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


class UncertaintyDraft(BaseModel):
    """The model picks a code-written threshold; code words the two outcomes."""

    question: Text
    why_open: Fact
    reading: Text
    bar: Text | None = Field(description="A threshold ID such as W1b, or null.")
    holds_when: Literal["at_or_above", "below", "happens", "does_not_happen"]
    event: Text | None
    event_refs: list[Text]
    if_holds: Text
    if_breaks: Text


class ConclusionsDraft(BaseModel):
    in_short: list[Text] = Field(min_length=1, max_length=3)
    uncertainties: list[UncertaintyDraft] = Field(min_length=1, max_length=3)
