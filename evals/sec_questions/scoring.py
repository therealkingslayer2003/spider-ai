"""Score retrieved passages by the copied sentences they contain."""

from collections.abc import Sequence

from pydantic import BaseModel

from app.domain.schemas.thesis_rag import FilingEvidenceExcerpt
from evals.sec_questions.models import NeededFact, SecQuestion

# Agreements, certificates and opinions attached to an 8-K.
_LEGAL_EXHIBITS = ("EX-1.", "EX-3.", "EX-4.", "EX-5.", "EX-10.")


class PassageScore(BaseModel):
    rank: int
    source: str
    facts: list[int]
    outdated: bool
    text: str


class QuestionScore(BaseModel):
    case_id: str
    asset: str
    kind: str
    question: str
    found: bool
    complete: bool
    out_of_date: bool
    first_rank: int | None
    candidate_ranks: list[int | None]
    legal_exhibits: int
    facts: list[str]
    passages: list[PassageScore]
    phrases: list[str] = []


def _plain(text: str) -> str:
    return " ".join(text.split())


def _states(text: str, fact: NeededFact) -> bool:
    return any(_plain(source.quote) in text for source in fact.any_of)


def _first(texts: Sequence[str], fact: NeededFact) -> int | None:
    return next((i for i, t in enumerate(texts, 1) if _states(t, fact)), None)


def score_question(
    question: SecQuestion,
    passages: Sequence[FilingEvidenceExcerpt],
    candidates: Sequence[FilingEvidenceExcerpt],
) -> QuestionScore:
    facts = question.required_evidence
    if not facts:
        raise ValueError("A question with no needed facts has nothing to retrieve")
    scored = []
    for passage in passages:
        text = _plain(passage.text)
        source = passage.source
        scored.append(
            PassageScore(
                rank=passage.rank,
                source=" ".join(
                    part
                    for part in (
                        source.form,
                        source.exhibit_type,
                        str(source.published_at.date()),
                    )
                    if part
                ),
                facts=[i for i, fact in enumerate(facts, 1) if _states(text, fact)],
                outdated=any(
                    _plain(old.quote) in text for old in question.outdated_evidence
                ),
                text=text,
            )
        )
    covered = {fact for passage in scored for fact in passage.facts}
    candidate_texts = [_plain(candidate.text) for candidate in candidates]
    return QuestionScore(
        case_id=question.case_id,
        asset=question.asset,
        kind=question.kind,
        question=question.question,
        found=bool(covered),
        complete=len(covered) == len(facts),
        out_of_date=not covered and any(p.outdated for p in scored),
        first_rank=next((p.rank for p in scored if p.facts), None),
        candidate_ranks=[_first(candidate_texts, fact) for fact in facts],
        legal_exhibits=sum(
            (p.source.exhibit_type or "").startswith(_LEGAL_EXHIBITS) for p in passages
        ),
        facts=[fact.fact for fact in facts],
        passages=scored,
    )
