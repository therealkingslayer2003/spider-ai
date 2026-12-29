import pytest

from app.domain.schemas.sec_analyst import SecAnswer
from evals.sec_questions import grade
from evals.sec_questions.answers import AnswerScore
from evals.sec_questions.grade import (
    GradedAnswer,
    Judgement,
    agreement,
    code_grade,
    grade_answer,
    judge_client,
    judge_prompt,
    load_hand_grades,
)
from tests.evals.test_sec_questions import _question


def _score(status: str | None = "answered", **changes) -> AnswerScore:
    answer = status and SecAnswer.model_validate(
        {
            "status": status,
            "facts": [{"text": "Sales rose 12%.", "sources": [1]}],
            "reading": None,
            "missing": None,
            "sources": [
                {
                    "number": 1,
                    "form": "10-Q",
                    "exhibit": None,
                    "filed": "2026-10-01",
                    "section": "Results",
                    "url": "https://www.sec.gov/a",
                    "excerpt": "Net sales grew 12% to $5 billion.",
                }
            ],
            **changes,
        }
    )
    return AnswerScore(
        case_id="q",
        question="q",
        expected="answered",
        reference="r",
        in_passages=[],
        cited=[],
        seconds=1,
        answer=answer or None,
        error=None if answer else "timeout",
    )


class _Judge:
    def __init__(self, *replies: Judgement | Exception) -> None:
        self.replies = list(replies)
        self.prompts: list[str] = []

    async def generate(self, message, *, response_schema):
        self.prompts.append(message)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _judgement(**changes) -> Judgement:
    return Judgement.model_validate(
        {
            "reason": "r",
            "main_point_right": True,
            "missing": [],
            "false_statements": [],
            **changes,
        }
    )


def test_code_alone_grades_failed_and_declined_answers() -> None:
    unanswerable = _question(
        expected_status="insufficient_evidence", required_evidence=[]
    )
    declined = _score("insufficient_evidence")

    def graded(question, score):
        found = code_grade(question, score)
        return found and found.grade

    assert graded(_question(), _score(None)) == "wrong"
    assert graded(_question(), declined) == "declined"
    assert graded(unanswerable, declined) == "right"
    assert graded(unanswerable, _score()) == "wrong"
    assert graded(_question(), _score()) is None


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, "right"),
        ({"missing": ["the cause"]}, "flaw"),
        ({"false_statements": ["12% is 2025"]}, "flaw"),
        ({"main_point_right": False}, "wrong"),
    ],
)
async def test_code_turns_the_findings_into_the_grade(changes, expected) -> None:
    found = await grade_answer(
        _Judge(_judgement(**changes)), _question(), _score(), timeout=1
    )

    assert (found.grade, found.decided_by) == (expected, "judge")


async def test_a_broken_judge_gives_no_grade() -> None:
    once = _Judge(ValueError("no JSON"), _judgement())
    always = _Judge(ValueError("no JSON"), ValueError("no JSON"))

    assert (await grade_answer(once, _question(), _score(), timeout=1)).grade == "right"
    failed = await grade_answer(always, _question(), _score(), timeout=1)
    assert failed.grade is None
    assert "no JSON" in failed.reason


def test_the_judge_reads_reference_needed_facts_and_cited_passages() -> None:
    question = _question(reviewer_note="Fiscal 2022 ends in January 2023.")

    prompt = judge_prompt(question, _score())

    assert question.reference_answer in prompt
    assert question.required_evidence[0].fact in prompt
    assert "Fiscal 2022 ends in January 2023." in prompt
    assert "Net sales grew 12% to $5 billion." in prompt


def test_a_model_never_grades_its_own_family(monkeypatch) -> None:
    settings = grade.get_eval_settings().model_copy(
        update={"eval_sec_judge_model": "gpt-oss:120b-cloud"}
    )
    monkeypatch.setattr(grade, "get_eval_settings", lambda: settings)

    with pytest.raises(SystemExit, match="its own answers"):
        judge_client("gpt-oss:20b")


def test_agreement_counts_problems_found_and_false_alarms() -> None:
    found = agreement(
        [("right", "right"), ("right", "flaw"), ("flaw", "wrong"), ("wrong", "right")]
    )

    assert found["same_grade"] == 1
    assert (found["imperfect_found"], found["imperfect_by_hand"]) == (1, 2)
    assert found["right_but_marked_down"] == 1


def test_an_ungraded_answer_is_reported_apart() -> None:
    run = {
        "set": "v2",
        "run_id": "a",
        "judge": "m",
        "judge_version": "v",
        "totals": {"not graded": 1},
        "agreement": {},
    }
    item = GradedAnswer(case_id="q", grade=None, decided_by="judge", reason="timeout")

    assert "## q: not graded" in grade.render(run, [item])


def test_hand_grades_split_every_grade_between_tuning_and_check() -> None:
    grades = load_hand_grades()

    assert len({(g.set, g.case_id) for g in grades}) == len(grades) == 82
    parts = {
        part: [g.grade for g in grades if g.part == part] for part in ("tune", "check")
    }
    assert set(parts["tune"]) == set(parts["check"]) == set(grade.GRADES)
