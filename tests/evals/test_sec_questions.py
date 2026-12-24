from datetime import UTC, datetime

import pytest

from app.domain.schemas.thesis_rag import (
    FilingDocumentVersion,
    FilingEvidenceExcerpt,
    FilingEvidenceSource,
)
from evals.sec_questions.models import SecQuestion, load_corpora, load_questions
from evals.sec_questions.run import totals
from evals.sec_questions.scoring import score_question


def _source(quote: str) -> dict:
    return {
        "accession_number": "1",
        "filename": "a.htm",
        "form": "10-Q",
        "exhibit_type": None,
        "published": "2026-10-01",
        "quote": quote,
    }


def _question(**changes) -> SecQuestion:
    return SecQuestion.model_validate(
        {
            "case_id": "q",
            "asset": "META",
            "issuer_cik": "0001326801",
            "as_of": "2026-12-17T00:00:00Z",
            "split": "development",
            "kind": "lookup",
            "question": "Did Meta cut jobs?",
            "expected_status": "answered",
            "reference_answer": "Yes.",
            "required_evidence": [
                {"fact": "jobs", "any_of": [_source("cut 8,000 jobs"), _source("x1")]},
                {"fact": "cost", "any_of": [_source("cost $1 billion")]},
            ],
            "outdated_evidence": [_source("no cuts are planned")],
            "reviewer_note": None,
            "review_status": "approved",
            **changes,
        }
    )


def _passages(*texts: str, exhibit: str | None = None) -> list[FilingEvidenceExcerpt]:
    return [
        FilingEvidenceExcerpt(
            rank=rank,
            chunk_id=f"c{rank}",
            text=text,
            source=FilingEvidenceSource(
                document=FilingDocumentVersion(
                    document_id="d", content_sha256="a" * 64
                ),
                accession_number="1",
                filename="a.htm",
                form="8-K" if exhibit else "10-Q",
                exhibit_type=exhibit,
                source_url="https://www.sec.gov/a.htm",
                published_at=datetime(2026, 10, 1, tzinfo=UTC),
                source_locator="body",
            ),
        )
        for rank, text in enumerate(texts, 1)
    ]


def test_one_fact_is_found_and_all_facts_are_complete():
    some = _passages("Nothing here.", "We cut\n 8,000 jobs in May.")
    every = _passages("We cut 8,000 jobs.", "They cost $1 billion.")

    found = score_question(_question(), some, every)
    complete = score_question(_question(), every, every)

    assert (found.found, found.complete, found.first_rank) == (True, False, 2)
    assert found.candidate_ranks == [1, 2]
    assert complete.complete
    assert totals([found, complete])["mrr"] == 0.75


def test_an_old_passage_counts_only_when_no_current_fact_was_found():
    old = "At present no cuts are planned."
    assert score_question(_question(), _passages(old), []).out_of_date
    current = score_question(_question(), _passages(old, "cut 8,000 jobs"), [])
    assert not current.out_of_date


def test_only_agreements_count_as_legal_exhibits():
    agreement = score_question(_question(), _passages("x", exhibit="EX-10.1"), [])
    release = score_question(_question(), _passages("x", exhibit="EX-99.1"), [])
    assert (agreement.legal_exhibits, release.legal_exhibits) == (1, 0)


def test_a_question_needs_facts_unless_it_is_unanswerable():
    with pytest.raises(ValueError, match="no needed facts"):
        _question(required_evidence=[])
    unanswerable = _question(
        required_evidence=[], expected_status="insufficient_evidence"
    )
    with pytest.raises(ValueError, match="nothing to retrieve"):
        score_question(unanswerable, _passages("x"), [])


def test_the_dataset_loads_with_a_filing_set_for_every_company():
    questions = load_questions()
    assert len(questions) == 36
    assert sum(q.split == "holdout" for q in questions) == 12
    assert {q.asset for q in questions} == set(load_corpora())
