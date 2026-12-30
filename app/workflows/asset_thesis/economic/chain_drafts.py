"""What the model fills in for the chain thesis; code adds IDs, checks, and dates."""

from typing import Literal

from pydantic import BaseModel, Field

from app.domain.schemas.economic_chains import (
    BetSize,
    Claim,
    Direction,
    OpenQuestion,
    Refs,
    Size,
    Strength,
    Text,
    Where,
)


class FactPick(BaseModel):
    """A fact the model chooses and code prints, so it cannot be retold wrongly."""

    ref: Text
    words: str = Field(
        description="For a passage (E): the sentence that matters, copied. For a "
        "figure (F): empty."
    )


class BetDraft(BaseModel):
    name: Text
    what: Claim
    stake: list[FactPick]
    expects: list[FactPick]
    today: BetSize
    line_refs: Refs
    payoff: Text


class BusinessDraft(BaseModel):
    business_model: Claim
    earns_now: Refs
    strength: Strength
    strength_for: Refs
    strength_against: Refs
    bets: list[BetDraft]


class StepDraft(BaseModel):
    text: Text
    refs: Refs
    basis: Literal["shown", "inferred"]


class ChainDraft(BaseModel):
    title: Text
    kind: Literal["change", "catalyst", "risk"]
    start: list[FactPick]
    steps: list[StepDraft]
    reaches: Text
    direction: Direction
    size: Size
    size_against: Refs
    timing: Text


class ChainsDraft(BaseModel):
    chains: list[ChainDraft]


class StepVerdict(BaseModel):
    chain: Text = Field(description="The chain ID, such as C2.")
    step: int = Field(description="The step number, from 1.")
    verdict: Literal["supported", "inference", "contradicted"]
    quote: str
    reason: Text


class ChainReview(BaseModel):
    chain: Text
    size: Size


class ChecksDraft(BaseModel):
    verdicts: list[StepVerdict]
    reviews: list[ChainReview]


class ClaimVerdict(BaseModel):
    claim: Text = Field(description="The claim ID, such as B2.")
    verdict: Literal["supported", "inference", "contradicted"]
    quote: str
    reason: Text


class ClaimChecksDraft(BaseModel):
    verdicts: list[ClaimVerdict]


class Repeat(BaseModel):
    keep: Text
    drop: Text
    same_cause: Text


class RepeatsDraft(BaseModel):
    repeats: list[Repeat]


class SignalDraft(BaseModel):
    chain: Text
    signal: Text
    where: Where
    where_detail: Text
    if_confirms: Text
    if_breaks: Text


class ConclusionsDraft(BaseModel):
    in_short: list[Text]
    questions: list[OpenQuestion]
    watch: list[SignalDraft]
