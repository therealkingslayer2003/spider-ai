"""Contracts for the Thesis v1 eval: dataset, frozen inputs, runs, findings."""

from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field

from app.domain.schemas.asset_thesis import StockAssetThesis

DATASET = Path("evals/datasets/thesis_v1_companies.jsonl")
REPORTS = Path("evals/reports/thesis_v1")

Expectation = Literal["complete", "thin_coverage", "no_coverage", "unsupported_filer"]


class CompanyCase(BaseModel):
    ticker: str
    expect: Expectation
    why: str


class FrozenCase(BaseModel):
    ticker: str
    status: Literal["frozen", "drifted", "failed"]
    fingerprint: str | None = None
    corpus_id: str | None = None
    consensus_items: int = 0
    data_gaps: list[str] = Field(default_factory=list)
    error: str | None = None


class FreezeManifest(BaseModel):
    """Every case is replayed at this as_of, so runs share identical inputs."""

    as_of: AwareDatetime
    created_at: AwareDatetime
    cases: list[FrozenCase]


class RunArtifact(BaseModel):
    """One Thesis run on frozen inputs, with what the judge needs offline."""

    ticker: str
    expect: Expectation
    as_of: AwareDatetime
    research_id: str
    model: str
    prompt_versions: dict[str, str]
    method_version: str
    started_at: datetime
    seconds: float
    status: Literal["completed", "failed"]
    error: str | None = None
    trace_file: str | None = Field(
        default=None, description="Plain-text LLM trace: reasoning, output, prompt."
    )
    inputs_fingerprint: str | None = None
    frozen_fingerprint: str | None = None
    thesis: StockAssetThesis | None = None
    dropped_claims: list[str] = Field(default_factory=list)
    evidence_texts: dict[str, str] = Field(
        default_factory=dict,
        description="Full text of each cited filing chunk, by evidence ID.",
    )


Verdict = Literal["supported", "partially_supported", "unsupported", "not_checkable"]


class Claim(BaseModel):
    claim_id: str = Field(description="ticker:field path")
    ticker: str
    section: str
    kind: Literal["fact", "inference"] = Field(
        default="fact",
        description=(
            "A fact must be in its sources; an inference must follow from them."
        ),
    )
    text: str
    evidence_ids: list[str]
    evidence: dict[str, str] = Field(description="Evidence ID -> rendered source.")


class JudgedClaim(Claim):
    verdict: Verdict | None = None
    decided_by: Literal["judge", "code"] = "judge"
    judge: str | None = Field(default=None, description="Model and reasoning effort.")
    judge_version: str | None = None
    judge_reasoning: str | None = Field(
        default=None, description="The judge model's reasoning, when it returns any."
    )
    judge_raw_output: str | None = Field(
        default=None, description="A failed call's reply text, to see why it failed."
    )
    reason: str | None = None
    error: str | None = None
