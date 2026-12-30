from pydantic import BaseModel, Field

from app.workflows.sec_analyst.schemas import AnswerFact, AnswerSource, AnswerStatus


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    asset: str | None = Field(
        default=None,
        description="A US ticker; its SEC filings are then used for the answer",
    )


class ChatResponse(BaseModel):
    """``answer`` is always readable alone; the rest is set for filing answers."""

    answer: str
    model: str
    company: str | None = None
    status: AnswerStatus | None = None
    judgement: str | None = None
    facts: list[AnswerFact] = Field(default_factory=list)
    reading: str | None = None
    missing: str | None = None
    sources: list[AnswerSource] = Field(default_factory=list)
