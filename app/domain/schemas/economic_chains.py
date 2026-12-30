"""The chain thesis: the business, its bets, and the cause-and-effect chains.

A prototype of the economic thesis in which the model retells no facts and
makes no forecast. Code writes every figure (``F``) and shows filing passages
(``E``). The model picks the facts that matter, which code prints word for word,
and joins them into chains: what is known today, then one link at a time, until a
bet or a business line is reached. Each link is marked as
shown by its references or inferred by us. What to watch is the disclosure or
event that would confirm or break a link, with how much of the business the
chain reaches if it plays out.
"""

import re
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    Field,
    StringConstraints,
)

from app.domain.schemas.asset_thesis import ThesisEvidence
from app.domain.schemas.economic_thesis import Reference, StockLabel

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _ids_only(refs: object) -> object:
    """A small model writes "F8 (cash $133 billion)" where "F8" is asked for."""
    if not isinstance(refs, list) or not all(isinstance(r, str) for r in refs):
        return refs
    found = [i for r in refs for i in (re.findall(r"\b[FE]\d+\b", r) or [r])]
    return list(dict.fromkeys(found))


Refs = Annotated[
    list[Text],
    BeforeValidator(_ids_only),
    Field(description="Reference IDs such as F3 or E12."),
]

Size = Literal["core", "material", "limited"]
BetSize = Literal["core", "part", "new"]
Strength = Literal["strong", "solid", "mixed", "weak"]
Direction = Literal["helps", "hurts", "could_go_either_way"]
Where = Literal[
    "results_letter",
    "quarterly_report",
    "annual_report",
    "current_report",
    "proxy_statement",
    "outside_source",
]


class Claim(BaseModel):
    """What the cited references state: retold in words, or printed by code."""

    text: Text
    refs: Refs


class Bet(BaseModel):
    """Where management is putting money and attention, and expects profit from."""

    name: Text = Field(description="The market or product, in a few words.")
    what: Claim = Field(description="What the company is building or entering.")
    stake: Claim = Field(
        description="What it has committed: spending, capacity, deals, or people."
    )
    expects: Claim | None = Field(
        default=None, description="What management says it expects from it."
    )
    today: BetSize = Field(
        description="How much of today's business it is: the line that carries most "
        "revenue or profit, a smaller line, or not yet a line."
    )
    line_refs: Refs = Field(
        description="The business-line figures that show how large it is today."
    )
    payoff: Text = Field(description="Our reading: how it is meant to earn money.")


class BusinessView(BaseModel):
    business_model: Claim
    earns_now: list[Claim]
    strength: Strength
    strength_reasons: list[Claim]
    bets: list[Bet]


class Step(BaseModel):
    text: Text
    refs: Refs
    basis: Literal["shown", "inferred"] = Field(
        description="shown: the refs state it; inferred: our reasoning."
    )
    check: Text | None = Field(
        default=None, description="Why a checker found it inferred, written by code."
    )


class Chain(BaseModel):
    id: Text
    title: Text
    kind: Literal["change", "catalyst", "risk"]
    start: Claim = Field(description="What is known today: event, decision, state.")
    steps: list[Step]
    reaches: Text = Field(description="The bet, business line, or whole business.")
    direction: Direction
    size: Size
    size_against: Refs
    size_reason: Text = Field(description="The size figures, printed by code.")
    timing: Text
    topic: Text = Field(description="The material it was found in, set by code.")


class OpenQuestion(BaseModel):
    question: Text
    chain: Text
    step: int = Field(description="The inferred step of the chain it tests, from 1.")
    why_open: Claim


class WatchSignal(BaseModel):
    chain: Text
    signal: Text
    where: Where
    where_detail: Text
    when: Text = Field(description="Written by code from the filing schedule.")
    if_confirms: Text
    if_breaks: Text
    reaches: Text
    size: Size
    size_against: Refs


class ChainThesis(BaseModel):
    asset: Text
    company_name: Text
    researched_at: AwareDatetime
    latest_period_end: str | None
    mode: Literal["single", "split"]
    label: StockLabel
    in_short: list[Text]
    business: BusinessView
    chains: list[Chain]
    questions: list[OpenQuestion]
    watch: list[WatchSignal]
    references: list[Reference]
    sources: list[ThesisEvidence]
    data_gaps: list[Text]


def chain_refs(value: object) -> set[str]:
    """Every reference ID a part of the thesis cites."""
    found: set[str] = set()
    if isinstance(value, BaseModel):
        for key in type(value).model_fields:
            child = getattr(value, key)
            if key in {"refs", "size_against", "line_refs"} and isinstance(child, list):
                found |= set(child)
            else:
                found |= chain_refs(child)
    elif isinstance(value, list | tuple):
        for item in value:
            found |= chain_refs(item)
    return found
