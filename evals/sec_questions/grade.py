"""Grade saved answers: ``python -m evals.sec_questions.grade --set v2 --run-id first``.

A second model (``EVAL_SEC_JUDGE_MODEL``) reads each answer beside its reference and the
passages it cites. It says whether the main point is right, which needed facts are
missing and which statements are false; code turns that into the grade. Whether the app
declined is decided by code alone.

Where hand grades exist (``sec_answer_grades.jsonl``) the report also shows how often
the judge agrees. Its wording was tuned on the ``tune`` part, so only the ``check`` part
says how far to trust it.
"""

import argparse
import asyncio
import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from app.core.config import get_settings
from evals.asset_snapshot.config import get_eval_settings
from evals.asset_snapshot.eval_llm import EvalOllamaClient
from evals.sec_questions.answers import AnswerScore
from evals.sec_questions.cost import measured
from evals.sec_questions.models import (
    DATASETS,
    SETS,
    SecQuestion,
    dataset_path,
    load_questions,
    report_folder,
)

JUDGE_VERSION = "sec-answer-judge-v1"
HAND_GRADES = DATASETS / "sec_answer_grades.jsonl"

Grade = Literal["right", "flaw", "wrong", "declined"]
GRADES: tuple[Grade, ...] = ("right", "flaw", "wrong", "declined")

_RUBRIC = """\
You grade an answer about a company's SEC filings. Judge only what is given below: the
reference, the facts the answer needs, and the passages the answer cites.

1. main_point_right: would a reader who trusts the answer come away with the right
   conclusion? False when the headline figure, name, direction or cause is wrong or
   belongs to another period, segment or measure, or when the answer does not address
   the question. True when it is right but incomplete, when one of several items is
   wrong or missing, or when both figures of a change are given without the difference:
   list the problems under 2 and 3 instead.
2. missing: the needed facts that the answer does not state, in its facts or its
   reading. The same thing in other words, rounded, or in another unit is stated. Do not
   list details that only the reference mentions.
3. false_statements: statements of the answer that a passage or the reference
   contradicts: a wrong figure, unit, period, name, or a part given as the whole. An
   extra detail that the reference does not mention is not false. Check it against the
   cited passages; if they do not settle it, do not list it.

The reference can be short, and its wording is not the standard. Differences in
rounding, order, length or style never count."""


class Judgement(BaseModel):
    reason: str = Field(description="Compare answer and reference in 1-3 sentences")
    main_point_right: bool
    missing: list[str] = Field(description="Needed facts the answer does not state")
    false_statements: list[str] = Field(
        description="Statements contradicted by a passage or the reference"
    )


class GradedAnswer(BaseModel):
    case_id: str
    grade: Grade | None
    decided_by: Literal["code", "judge"]
    reason: str
    missing: list[str] = []
    false_statements: list[str] = []


class HandGrade(BaseModel):
    set: str
    run_id: str
    case_id: str
    grade: Grade
    reason: str
    part: Literal["tune", "check"]
    graded_by: str


class Judge(Protocol):
    async def generate[T: BaseModel](
        self, message: str, *, response_schema: type[T]
    ) -> T: ...


def judge_prompt(question: SecQuestion, score: AnswerScore) -> str:
    answer = score.answer
    assert answer is not None
    needed = "\n".join(f"- {item.fact}" for item in question.required_evidence)
    facts = "\n".join(f"- {fact.text} {fact.sources}" for fact in answer.facts)
    passages = "\n\n".join(
        f"[{item.number}] {item.form} {item.exhibit or ''}, filed {item.filed}, "
        f"{item.section}\n{item.excerpt}"
        for item in answer.sources
    )
    note = f"\nNote: {question.reviewer_note}" if question.reviewer_note else ""
    return (
        f"{_RUBRIC}\n\n## Question\n{question.question}\n\n"
        f"## Reference\n{question.reference_answer}{note}\n\n"
        f"## Needed facts\n{needed}\n\n"
        f"## Answer to grade\nFacts:\n{facts}\n"
        f"Reading: {answer.reading or '(none)'}\n"
        f"Said to be missing from the filings: {answer.missing or '(nothing)'}\n\n"
        f"## Passages the answer cites\n{passages}"
    )


def code_grade(question: SecQuestion, score: AnswerScore) -> GradedAnswer | None:
    """What needs no judge: failed runs, and whether the app declined."""
    if score.answer is None:
        grade, reason = "wrong", f"No answer: {score.error}"
    elif question.expected_status == "insufficient_evidence":
        right = score.answer.status == "insufficient_evidence"
        grade = "right" if right else "wrong"
        reason = "Declined, as it should" if right else "Should have declined"
    elif score.answer.status == "insufficient_evidence":
        grade, reason = "declined", "Declined although the filings answer it"
    else:
        return None
    return GradedAnswer(
        case_id=question.case_id, grade=grade, decided_by="code", reason=reason
    )


def as_grade(judgement: Judgement) -> Grade:
    if not judgement.main_point_right:
        return "wrong"
    return "flaw" if judgement.missing or judgement.false_statements else "right"


async def grade_answer(
    judge: Judge,
    question: SecQuestion,
    score: AnswerScore,
    *,
    timeout: float,
    retries: int = 1,
) -> GradedAnswer:
    decided = code_grade(question, score)
    if decided is not None:
        return decided
    error = ""
    for _ in range(retries + 1):
        try:
            found = await asyncio.wait_for(
                judge.generate(
                    judge_prompt(question, score), response_schema=Judgement
                ),
                timeout=timeout,
            )
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            continue
        return GradedAnswer(
            case_id=question.case_id,
            grade=as_grade(found),
            decided_by="judge",
            reason=found.reason,
            missing=found.missing,
            false_statements=found.false_statements,
        )
    # Not a grade: a broken judge must not look like a bad answer.
    return GradedAnswer(
        case_id=question.case_id, grade=None, decided_by="judge", reason=error
    )


def judge_client(answer_model: str) -> EvalOllamaClient:
    settings = get_eval_settings()
    model = settings.eval_sec_judge_model
    if not model:
        raise SystemExit("Set EVAL_SEC_JUDGE_MODEL in .env")
    if _family(model) == _family(answer_model):
        raise SystemExit(f"{model} would grade its own answers")
    return EvalOllamaClient(
        model=model,
        base_url=settings.eval_sec_judge_base_url or get_settings().ollama_base_url,
        num_ctx=settings.eval_sec_judge_num_ctx,
        reasoning=settings.eval_sec_judge_reasoning,
    )


def _family(model: str) -> str:
    """gpt-oss:20b, gpt-oss:20b-cloud and gpt-oss:120b are one family."""
    return model.split(":")[0]


def load_hand_grades(path: Path = HAND_GRADES) -> list[HandGrade]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [HandGrade.model_validate_json(line) for line in lines if line.strip()]


def agreement(pairs: Sequence[tuple[Grade, Grade]]) -> dict[str, int]:
    """``pairs`` = (hand, judge), without the grades code decides."""
    return {
        "answers": len(pairs),
        "same_grade": sum(hand == judge for hand, judge in pairs),
        "right_by_hand": sum(hand == "right" for hand, _ in pairs),
        "right_by_judge": sum(judge == "right" for _, judge in pairs),
        "imperfect_by_hand": sum(hand != "right" for hand, _ in pairs),
        "imperfect_found": sum(h != "right" and j != "right" for h, j in pairs),
        "right_but_marked_down": sum(h == "right" and j != "right" for h, j in pairs),
    }


def render(run: dict, graded: Sequence[GradedAnswer]) -> str:
    out = [f"# Judge: {run['set']}, run {run['run_id']}", ""]
    out += [f"Judge `{run['judge']}`, {run['judge_version']}.", ""]
    out += [f"- {name}: {count}" for name, count in run["totals"].items()]
    for part, found in run["agreement"].items():
        out += ["", f"Against hand grades, {part} part:"]
        out += [f"- {name.replace('_', ' ')}: {count}" for name, count in found.items()]
    for item in graded:
        if item.grade == "right":
            continue
        out += ["", f"## {item.case_id}: {item.grade or 'not graded'}", "", item.reason]
        out += [f"- Missing: {text}" for text in item.missing]
        out += [f"- False: {text}" for text in item.false_statements]
    return "\n".join(out) + "\n"


async def grade_run(
    name: str, run_id: str, case_ids: Sequence[str] | None = None
) -> tuple[dict, list[GradedAnswer]]:
    folder = report_folder(name, run_id)
    saved = json.loads((folder / "answers.json").read_text(encoding="utf-8"))
    questions = {q.case_id: q for q in load_questions(dataset_path(name))}
    scores = [AnswerScore.model_validate(item) for item in saved["answers"]]
    if case_ids is not None:
        scores = [s for s in scores if s.case_id in case_ids]
    judge = judge_client(saved["model"])
    settings = get_eval_settings()
    slots = asyncio.Semaphore(settings.eval_sec_judge_concurrency)

    async def one(score: AnswerScore) -> GradedAnswer:
        async with slots:
            return await grade_answer(
                judge,
                questions[score.case_id],
                score,
                timeout=settings.eval_sec_judge_timeout_seconds,
            )

    with measured() as cost:
        graded = list(await asyncio.gather(*map(one, scores)))
    counts = Counter(item.grade or "not graded" for item in graded)
    by_hand = {
        item.case_id: item
        for item in load_hand_grades()
        if (item.set, item.run_id) == (name, run_id)
    }
    pairs: dict[str, list[tuple[Grade, Grade]]] = {}
    for item in graded:
        hand = by_hand.get(item.case_id)
        if hand and item.grade and item.decided_by == "judge":
            pairs.setdefault(hand.part, []).append((hand.grade, item.grade))
    run = {
        "set": name,
        "run_id": run_id,
        "judge": f"{judge.model_name} (reasoning {judge.reasoning or 'default'})",
        "judge_version": JUDGE_VERSION,
        "cost": cost.model_dump(),
        "totals": {g: counts[g] for g in (*GRADES, "not graded")},
        "agreement": {part: agreement(found) for part, found in sorted(pairs.items())},
    }
    return run, graded


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", choices=SETS, required=True)
    parser.add_argument("--run-id", required=True, help="a run of evals ... answers")
    parser.add_argument(
        "--part", choices=("tune", "check"), help="only answers with such a hand grade"
    )
    args = parser.parse_args()
    cases = None
    if args.part:
        cases = [
            item.case_id
            for item in load_hand_grades()
            if (item.set, item.run_id, item.part) == (args.set, args.run_id, args.part)
        ]
    run, graded = asyncio.run(grade_run(args.set, args.run_id, cases))
    folder = report_folder(args.set, args.run_id)
    stem = f"judge_{args.part}" if args.part else "judge"
    payload = {**run, "answers": [item.model_dump() for item in graded]}
    (folder / f"{stem}.json").write_text(
        json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    (folder / f"{stem}.md").write_text(render(run, graded), encoding="utf-8")
    print(json.dumps(run, indent=1))


if __name__ == "__main__":
    main()
