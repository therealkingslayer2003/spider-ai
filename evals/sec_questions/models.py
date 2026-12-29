"""The question set: needed facts as sentences copied from filings."""

import json
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.domain.schemas.thesis_rag import FilingCorpusVersion

DATASETS = Path("evals/datasets")
REPORTS = Path("evals/reports/sec_questions")
# Built by ``evals.sec_questions.public``: the questions are not ours to publish.
PUBLIC_DATA = Path("data/eval-datasets")
PUBLIC_SETS = ("financebench", "secque")
# v1: META, NVDA, ETSY, the tuning set. v2: ten companies it was never tuned on.
SETS = ("v1", "v2", *PUBLIC_SETS)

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
    # Only when a company is asked about at more than one date.
    filings: str | None = None
    as_of: AwareDatetime
    split: Split
    kind: Literal["lookup", "cause", "what_if", "judgement", "unanswerable"]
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

    @property
    def filing_set(self) -> str:
        """The key of its filings in the pinned corpora."""
        return self.filings or self.asset


def dataset_path(name: str) -> Path:
    folder = PUBLIC_DATA if name in PUBLIC_SETS else DATASETS
    return folder / f"sec_questions_{name}.jsonl"


def corpora_path(name: str) -> Path:
    return DATASETS / f"sec_questions_{name}.corpora.json"


def report_folder(name: str, run_id: str) -> Path:
    """Every set reports on its own, so no score or trace mixes two of them."""
    return REPORTS / name / run_id


def approved_questions(name: str, split: Split) -> list[SecQuestion]:
    """Drafts never run: a held-out question can only be used once."""
    return [
        q
        for q in load_questions(dataset_path(name))
        if q.split == split and q.review_status == "approved"
    ]


def load_questions(path: Path) -> list[SecQuestion]:
    questions = [
        SecQuestion.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len({q.case_id for q in questions}) != len(questions):
        raise ValueError("Duplicate question ID")
    return questions


def load_corpora(path: Path) -> dict[str, FilingCorpusVersion]:
    """The filing sets the questions were written against, by ``filing_set``."""
    return {
        asset: FilingCorpusVersion.model_validate(corpus)
        for asset, corpus in json.loads(path.read_text(encoding="utf-8")).items()
    }
