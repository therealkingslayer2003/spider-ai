"""Answers the isolated filing question-and-answer pipeline returns."""

import re
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.domain.schemas.asset_thesis import ThesisClaim
from app.filings.schemas import (
    FilingEvidenceBundle,
    FilingEvidenceSource,
    FilingPackedContext,
    FilingRetrievalRequest,
    Text,
)


class FilingResearchAnswer(BaseModel):
    status: Literal["answered", "partial_evidence", "insufficient_evidence"] = Field(
        description=(
            "Answered if all requested parts are supported; partial_evidence if "
            "some requested parts are supported and others missing; "
            "insufficient_evidence if none are supported."
        )
    )
    answer: ThesisClaim | None = Field(
        default=None,
        description=(
            "Direct answer with evidence IDs; required for answered and "
            "partial_evidence, absent only for insufficient_evidence."
        ),
    )
    supported_claims: list[ThesisClaim] = Field(
        default_factory=list,
        description=(
            "Additional distinct sourced facts needed for the answer; may be empty."
        ),
    )
    interpretations: list[ThesisClaim] = Field(
        default_factory=list,
        description="Only material analysis beyond source facts; may be empty.",
    )
    assumptions: list[ThesisClaim] = Field(
        default_factory=list,
        description=(
            "Only material analytical premises, never reported labels or periods; "
            "may be empty."
        ),
    )
    uncertainties: list[ThesisClaim] = Field(
        default_factory=list,
        description=(
            "Only unresolved uncertainty material to the question; may be empty."
        ),
    )
    missing_data: list[ThesisClaim] = Field(
        default_factory=list,
        description=(
            "Only an explicitly requested fact or component that cannot be answered; "
            "never optional extra detail; empty for a complete answer."
        ),
    )

    @model_validator(mode="after")
    def validate_support(self) -> "FilingResearchAnswer":
        if self.status in {"answered", "partial_evidence"}:
            if self.answer is None and self.supported_claims:
                # A valid lead claim is a deterministic answer when the model
                # omits the optional summary field.
                self.answer = self.supported_claims[0]
            if self.answer is None or not self.answer.evidence_ids:
                raise ValueError("An answered research question needs a cited answer")
            if any(not claim.evidence_ids for claim in self.supported_claims):
                raise ValueError("Supported factual claims require evidence IDs")
            if self.status == "answered" and self.missing_data:
                raise ValueError("Missing requested data requires partial_evidence")
            if self.status == "partial_evidence" and not self.missing_data:
                raise ValueError("Partial evidence must identify missing data")
        elif (
            self.answer is not None
            or self.supported_claims
            or self.interpretations
            or self.assumptions
            or self.uncertainties
            or not self.missing_data
        ):
            raise ValueError("Insufficient evidence needs missing data, not facts")
        claims = [
            *self.supported_claims,
            *self.interpretations,
            *self.assumptions,
            *self.uncertainties,
            *self.missing_data,
        ]
        if self.answer is not None:
            claims.append(self.answer)
        for claim in claims:
            inline_ids = set(re.findall(r"\bE[1-9]\d*\b", claim.text))
            if not inline_ids.issubset(claim.evidence_ids):
                raise ValueError(
                    "Inline evidence labels must also appear in evidence_ids"
                )
        return self


class FilingGenerationResult(BaseModel):
    request: FilingRetrievalRequest
    answer: FilingResearchAnswer
    references: dict[str, FilingEvidenceSource]
    model_version: Text
    prompt_version: Text
    estimated_prompt_tokens: int = Field(ge=0)
    estimated_output_tokens: int = Field(ge=0)


class FilingRagRun(BaseModel):
    """Self-contained stage outputs for later offline inspection and evaluation."""

    retrieval: FilingEvidenceBundle
    context: FilingPackedContext
    generation: FilingGenerationResult
