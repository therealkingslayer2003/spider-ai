"""The question set: needed facts as sentences copied from filings."""

import json
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.domain.schemas.thesis_rag import FilingCorpusVersion

DATASET = Path("evals/datasets/sec_questions_v1.jsonl")
CORPORA = Path("evals/datasets/sec_questions_v1.corpora.json")

Split = Literal["development", "holdout"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceQuote(_Strict):
    accession_number: str
    filename: str
    form: str
    exhibit_type: str | None
    published: str
    quote: str = Field(min_length=1)


class NeededFact(_Strict):
    fact: str
    any_of: list[SourceQuote] = Field(min_length=1)


class SecQuestion(_Strict):
    case_id: str
    asset: str
    issuer_cik: str
    as_of: AwareDatetime
    split: Split
    kind: Literal["lookup", "cause", "what_if", "unanswerable"]
    question: str
    expected_status: Literal["answered", "partial_evidence", "insufficient_evidence"]
    reference_answer: str
    required_evidence: list[NeededFact]
    outdated_evidence: list[SourceQuote]
    reviewer_note: str | None
    review_status: Literal["pending_manual_review", "approved"]

    @model_validator(mode="after")
    def evidence_matches_status(self) -> "SecQuestion":
        if (self.expected_status == "insufficient_evidence") == bool(
            self.required_evidence
        ):
            raise ValueError("Only an unanswerable question has no needed facts")
        return self


def load_questions(path: Path = DATASET) -> list[SecQuestion]:
    questions = [
        SecQuestion.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len({q.case_id for q in questions}) != len(questions):
        raise ValueError("Duplicate question ID")
    return questions


def load_corpora(path: Path = CORPORA) -> dict[str, FilingCorpusVersion]:
    """The filing set each company's questions were written against."""
    return {
        asset: FilingCorpusVersion.model_validate(corpus)
        for asset, corpus in json.loads(path.read_text(encoding="utf-8")).items()
    }
