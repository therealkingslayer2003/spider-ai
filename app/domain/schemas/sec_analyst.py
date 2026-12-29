"""An answer to an investor's question, with the filing passage behind each fact."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

AnswerStatus = Literal["answered", "partial_evidence", "insufficient_evidence"]


class DraftFact(BaseModel):
    text: str = Field(description="One fact in one or two plain sentences")
    refs: list[str] = Field(description="Passages that state it, such as E3")


class DraftAnswer(BaseModel):
    """What the model writes. Code checks it before anything reaches the user."""

    facts: list[DraftFact] = Field(
        description="The direct answer first, then the facts that explain it"
    )
    reading: str = Field(
        description="How the facts lead to each other; empty for a simple lookup"
    )
    # Not yes/no: for "is it profitable?" the model would answer the question here.
    coverage: Literal["stated", "partly_stated", "not_stated"] = Field(
        description="Whether the passages state what the question asks"
    )
    missing: str = Field(
        description="What the question asks that the passages do not state, or empty"
    )


class DraftCandidate(BaseModel):
    """A fact of an opinion question. The name comes first, so each is a new one."""

    name: str = Field(
        description=(
            "The candidate or point in two to four words without a date, new every time"
        )
    )
    text: str = Field(description="What the filings state about it, in plain words")
    refs: list[str] = Field(description="Passages that state it, such as E3")


class DraftJudgement(DraftAnswer):
    facts: list[DraftCandidate] = Field(  # type: ignore[assignment]
        max_length=4, description="The strongest candidates, or points on both sides"
    )


class AnswerFact(BaseModel):
    candidate: str | None = Field(default=None, description="Of an opinion question")
    text: str
    sources: list[int] = Field(min_length=1)


class AnswerSource(BaseModel):
    number: int
    form: str
    exhibit: str | None
    filed: date
    section: str | None
    url: str = Field(description="Opens the filing at the passage where it can")
    excerpt: str


class SecAnswer(BaseModel):
    status: AnswerStatus
    judgement: str | None = Field(
        default=None, description="Said first when only an opinion can settle it"
    )
    facts: list[AnswerFact]
    reading: str | None = Field(description="Our reading of the facts, not a fact")
    missing: str | None
    sources: list[AnswerSource]
    notes: list[str] = Field(default_factory=list, description="Retries and removals")
