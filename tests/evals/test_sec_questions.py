from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.domain.schemas.sec_analyst import SecAnswer
from app.domain.schemas.thesis_rag import (
    FilingDocumentVersion,
    FilingEvidenceExcerpt,
    FilingEvidenceSource,
)
from evals.sec_questions import judgement, models
from evals.sec_questions.answers import AnswerScore
from evals.sec_questions.models import (
    PUBLIC_SETS,
    SecQuestion,
    approved_questions,
    corpora_path,
    dataset_path,
    load_corpora,
    load_questions,
    report_folder,
)
from evals.sec_questions.public import join, load_notes
from evals.sec_questions.rewording import QUESTIONS, RememberingReranker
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
    questions = load_questions(dataset_path("v1"))
    assert len(questions) == 41
    assert sum(q.split == "holdout" for q in questions) == 12
    assert {q.asset for q in questions} == set(load_corpora(corpora_path("v1")))


def test_v2_is_held_out_and_shares_nothing_with_v1() -> None:
    first, second = (load_questions(dataset_path(name)) for name in ("v1", "v2"))
    assert len(second) == 40
    assert {q.split for q in second} == {"holdout"}
    assert len({q.asset for q in second}) == 10
    assert not {q.asset for q in first} & {q.asset for q in second}
    # Saved passages are named by question, so the IDs may not repeat.
    assert not {q.case_id for q in first} & {q.case_id for q in second}


@pytest.mark.parametrize("name", PUBLIC_SETS)
def test_public_notes_are_ready_and_hold_no_benchmark_text(name: str) -> None:
    notes = load_notes(name)
    corpora = load_corpora(corpora_path(name))

    assert {note.filings for note in notes} == set(corpora)
    assert {note.review_status for note in notes} == {"approved"}
    assert len({note.case_id for note in notes}) == len(notes)
    for note in notes:
        corrected = note.corrected_question or note.corrected_answer
        assert not corrected or note.reviewer_note, note.case_id
        for fact in note.required_evidence:
            for source in fact.any_of:
                assert source.published <= note.as_of.date().isoformat(), note.case_id


def test_a_public_question_keeps_the_benchmarks_words_unless_corrected() -> None:
    first, second = load_notes("financebench")[:2]
    first = first.model_copy(
        update={"corrected_question": None, "corrected_answer": None}
    )
    second = second.model_copy(
        update={"corrected_question": "Q2 fixed", "corrected_answer": "A2 fixed"}
    )
    rows = [
        {"financebench_id": first.source_id, "question": " Q1? ", "answer": "A1"},
        {"financebench_id": second.source_id, "question": "Q2?", "answer": "A2"},
    ]

    kept, corrected = join("financebench", [first, second], rows)

    assert (kept.question, kept.reference_answer) == ("Q1?", "A1")
    assert (corrected.question, corrected.reference_answer) == ("Q2 fixed", "A2 fixed")
    assert kept.split == "holdout"
    assert kept.filing_set == first.filings


def test_every_set_keeps_its_own_questions_and_reports() -> None:
    names = ("v1", "v2", *PUBLIC_SETS)
    assert len({report_folder(name, "base") for name in names}) == 4
    assert len({corpora_path(name) for name in names}) == 4
    # The benchmarks' own words stay in the ignored data folder.
    assert all(dataset_path(name).parts[0] == "data" for name in PUBLIC_SETS)
    assert _question().filing_set == "META"


def test_a_draft_question_never_runs(tmp_path, monkeypatch) -> None:
    drafts = [
        _question(case_id="a"),
        _question(case_id="b", review_status="pending_manual_review"),
    ]
    (tmp_path / "sec_questions_v1.jsonl").write_text(
        "\n".join(q.model_dump_json() for q in drafts), encoding="utf-8"
    )
    monkeypatch.setattr(models, "DATASETS", tmp_path)
    assert [q.case_id for q in approved_questions("v1", "development")] == ["a"]


def test_rewording_questions_only_tune() -> None:
    questions = load_questions(QUESTIONS)
    known = {q.case_id for q in load_questions(dataset_path("v1"))}

    assert {q.split for q in questions} == {"development"}
    assert not known & {q.case_id for q in questions}
    assert {q.asset for q in questions} <= set(load_corpora(corpora_path("v1")))


def test_judgement_questions_have_traps_in_both_halves() -> None:
    questions = load_questions(judgement.QUESTIONS)
    corpora = load_corpora(corpora_path(judgement.NAME))
    for split in ("development", "holdout"):
        half = [q for q in questions if q.split == split]
        assert {q.kind == judgement.NAME for q in half} == {True, False}
    assert {q.filing_set for q in questions} <= set(corpora)
    # An opinion needs at least two candidates to weigh.
    assert all(
        len(q.required_evidence) >= 2 for q in questions if q.kind == judgement.NAME
    )


def test_judgement_totals_count_candidates_and_direct_answers() -> None:
    def score(case_id: str, said: str | None, cited: list[bool]) -> AnswerScore:
        return AnswerScore(
            case_id=case_id,
            question="?",
            expected="answered",
            reference="",
            in_passages=[True] * len(cited),
            cited=cited,
            seconds=1,
            answer=SecAnswer(
                status="answered",
                judgement=said,
                facts=[],
                reading=None,
                missing=None,
                sources=[],
            ),
        )

    questions = [
        _question(case_id="a", kind="judgement"),
        _question(case_id="b", kind="judgement"),
        _question(case_id="c"),
        _question(case_id="d"),
    ]
    scores = [
        score("a", "A judgement.", [True, True]),
        score("b", None, [True, False]),
        score("c", None, [True]),
        score("d", "A judgement.", [True]),
    ]
    assert judgement.judgement_totals(questions, scores) == {
        "judgements": 2,
        "judgements_recognised": 1,
        "two_candidates_cited": 1,
        "candidates_in_passages": 4,
        "candidates_cited": 3,
        "settled_by_a_figure": 2,
        "kept_direct": 1,
    }


async def test_shared_reranker_scores_each_passage_once(tmp_path: Path) -> None:
    class Reranker:
        version = "fake"
        seen: list[str] = []

        async def score(self, question: str, passages: Sequence[str]) -> list[float]:
            self.seen += passages
            return [float(len(p)) for p in passages]

    path = tmp_path / "scores.json"
    first = RememberingReranker(Reranker(), path)
    assert await first.score("q", ["a", "bbb"]) == [1, 3]
    assert await first.score("q", ["bbb", "cc"]) == [3, 2]
    first.save()

    assert await RememberingReranker(Reranker(), path).score("q", ["cc", "a"]) == [2, 1]
    assert Reranker.seen == ["a", "bbb", "cc"]
