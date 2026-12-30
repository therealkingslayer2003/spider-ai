"""The economic thesis: what the business is, what is changing, what to watch.

Six sections. Code writes the figures, the stock label, and every threshold;
the model explains them and picks which threshold tests its reading. A fact cites
numbered references (``F`` figures, ``E`` filing passages); a reading of the facts
is kept in its own field.
"""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, model_validator

from app.domain.schemas.asset_thesis import ThesisEvidence

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Refs = Annotated[list[Text], Field(description="Reference IDs such as F3 or E12.")]

StockType = Literal["fast_grower", "steady", "cyclical", "recovering", "loss_making"]


class Reference(BaseModel):
    """One numbered figure or passage the thesis cites."""

    id: Text
    kind: Literal["figure", "passage"]
    text: Text
    where: Text | None = Field(default=None, description="The filing of a passage.")
    evidence_ids: list[Text]


class Fact(BaseModel):
    """A sentence the cited references state."""

    text: Text
    refs: Refs


class StockLabel(BaseModel):
    """Assigned by code from the company's own history."""

    type: StockType
    reason: Text
    distortion: Text | None = Field(
        default=None,
        description="Why reported figures mislead, e.g. a sold business or write-down.",
    )


class BusinessOverview(BaseModel):
    business_model: Fact
    how_it_makes_money: list[Fact]
    strength: Literal["strong", "solid", "mixed", "weak"]
    strength_reasons: list[Fact]


class BusinessChange(BaseModel):
    title: Text
    fact: Fact
    meaning: Text = Field(description="Our reading: what it does to the business.")
    lasting: Literal["lasting", "temporary", "unclear"]
    lasting_reason: Text


class EconomicCatalyst(BaseModel):
    title: Text
    fact: Fact
    effect: Text = Field(description="Our reading: how it moves the affected part.")
    affects: Literal["revenue", "costs", "cash", "share_count"]
    direction: Literal["helps", "hurts", "could_go_either_way"]
    timing: Text


class OutlookItem(BaseModel):
    """Management's own number for a coming period, checked against its source."""

    measure: Text
    period: Text
    low: float
    high: float
    unit: Literal["USD", "USD_per_share", "percent"]
    refs: Refs


class OutlookCheck(BaseModel):
    """What management forecast last time, and what happened."""

    text: Text
    result: Literal["above", "within", "below"]
    refs: Refs


class ManagementPlan(BaseModel):
    id: Text
    plan: Fact
    target: Text | None = None
    progress: Fact | None = None


class EconomicRisk(BaseModel):
    title: Text
    source: Literal["management", "our_analysis"]
    fact: Fact
    threatens_plan: Text | None = Field(description="Plan ID, e.g. M2.")
    effect: Text = Field(description="Our reading: what it would do, and how.")


class Uncertainty(BaseModel):
    """An open question whose answer would confirm or break our reading."""

    question: Text
    why_open: Fact
    reading: Text = Field(description="What we believe now.")
    holds_if: Text = Field(description="Written by code from the chosen threshold.")
    breaks_if: Text = Field(description="Written by code: every other result.")


class WatchItem(BaseModel):
    """One thing to check, with the number or event and what each result means."""

    question: Text | None = Field(
        default=None, description="The uncertainty this item helps to answer."
    )
    measure: Text
    level: Text = Field(description="Written by code: where it is now.")
    threshold: Text = Field(
        description="Written by code: which result holds the reading, which breaks it."
    )
    if_holds: Text
    if_breaks: Text
    when: Text
    where: Text
    refs: Refs


class EconomicThesis(BaseModel):
    asset: Text
    company_name: Text
    researched_at: AwareDatetime
    latest_period_end: date | None
    in_short: list[Text]
    label: StockLabel
    overview: BusinessOverview
    changes: list[BusinessChange]
    catalysts: list[EconomicCatalyst]
    outlook: list[OutlookItem]
    outlook_record: list[OutlookCheck]
    plans: list[ManagementPlan]
    risks: list[EconomicRisk]
    uncertainties: list[Uncertainty]
    watch: list[WatchItem]
    references: list[Reference]
    sources: list[ThesisEvidence]
    data_gaps: list[Text]

    @model_validator(mode="after")
    def every_reference_resolves(self) -> Self:
        known = {item.id for item in self.references}
        unknown = cited_refs(self) - known
        if unknown:
            raise ValueError(f"Unknown references: {', '.join(sorted(unknown))}")
        sources = {record.evidence_id for record in self.sources}
        missing = {e for r in self.references for e in r.evidence_ids} - sources
        if missing:
            raise ValueError(f"Unknown sources: {', '.join(sorted(missing))}")
        return self


def cited_refs(value: object) -> set[str]:
    """Every reference ID cited anywhere inside a contract object."""
    if isinstance(value, BaseModel):
        found = set(getattr(value, "refs", []))
        for name in type(value).model_fields:
            found |= cited_refs(getattr(value, name))
        return found
    if isinstance(value, list):
        return {ref for item in value for ref in cited_refs(item)}
    return set()
