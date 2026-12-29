import asyncio

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from evals.sec_questions.answers import AnswerScore
from evals.sec_questions.cost import Cost, Tokens, measured, total
from evals.sec_questions.grade import GradedAnswer
from evals.sec_questions.report import SetRun, render


def _reply(text: str) -> AIMessage:
    return AIMessage(
        content=text,
        usage_metadata={"input_tokens": 10, "output_tokens": 2, "total_tokens": 12},
        response_metadata={"model_name": "m"},
    )


async def test_parallel_questions_count_only_their_own_tokens():
    llm = GenericFakeChatModel(messages=iter([_reply("a")] * 3))

    async def ask(times: int) -> Cost:
        with measured() as cost:
            for _ in range(times):
                await llm.ainvoke("hi")
        return cost

    one, two = await asyncio.gather(ask(1), ask(2))

    assert one.tokens == {"m": Tokens(input=10, output=2)}
    assert two.tokens == {"m": Tokens(input=20, output=4)}
    assert total([one, two]).tokens["m"].input == 30
    # Adding up leaves the parts as they were.
    assert one.tokens["m"].input == 10


def _score(case_id: str, expected: str, supplied: list[bool]) -> AnswerScore:
    return AnswerScore(
        case_id=case_id,
        question=f"About {case_id}?",
        expected=expected,
        reference="",
        in_passages=supplied,
        cited=[False] * len(supplied),
        seconds=4,
        answer=None,
        cost=Cost(seconds=4, tokens={"m": Tokens(input=1000, output=50)}),
    )


def _grade(case_id: str, grade) -> GradedAnswer:
    return GradedAnswer(case_id=case_id, grade=grade, decided_by="judge", reason="why")


def _run(**changes) -> SetRun:
    values = {
        "set": "v2",
        "run_id": "r",
        "model": "m",
        "prompt": "p",
        "judge": "j",
        "settings": {"check_figures": False},
        "wall_seconds": 9,
        "scores": [
            _score("good", "answered", [True]),
            _score("bad", "answered", [True, False]),
            _score("unanswerable", "insufficient_evidence", []),
        ],
        "grades": [
            _grade("good", "right"),
            _grade("bad", "wrong"),
            _grade("unanswerable", "right"),
        ],
        "judge_cost": Cost(seconds=3),
        "search": [Cost(seconds=2)] * 3,
    }
    return SetRun(**{**values, **changes})


def test_a_correct_refusal_does_not_count_as_a_right_answer():
    page = render("T", [_run()], "What we learned")

    assert "| **1 of 2 (50%)** | 0 | 1 | 0 | 1 of 1 | 0 |" in page
    assert "2 of 3 (67%)" in page  # facts found by search
    assert "What we learned" in page
    assert "| Second reading of figures | off |" in page
    assert "`bad`: About bad?" in page and "`good`" not in page


def test_an_ungraded_answer_is_shown_as_such():
    grades = [
        _grade("good", None),
        _grade("bad", "right"),
        _grade("unanswerable", "right"),
    ]
    page = render("T", [_run(grades=grades, search=None)], "")

    assert "| 1 of 1 | 1 |" in page
    assert "**not graded** `good`" in page
    assert "not kept" in page


def test_runs_of_one_set_count_its_search_once():
    search = [Cost(seconds=2, tokens={"small": Tokens(input=5, output=1)})] * 3
    page = render("T", [_run(search=search), _run(run_id="r2", search=search)], "")

    assert page.count("| search phrases |") == 1
    assert "| **All sets** |  | `small` | 15 | 3 |" in page
