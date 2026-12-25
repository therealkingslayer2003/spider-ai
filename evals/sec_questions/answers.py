"""Write answers for the question set: ``python -m evals.sec_questions.answers``.

Uses the passages saved by ``evals.sec_questions.passages``. Code scores what code can
judge: whether the app answered or declined as expected, and whether the cited
passages hold the needed facts. Whether the wording is right is read by a person: the
report puts every answer next to its reference.
"""

import argparse
import asyncio
import json
import re
from collections.abc import Sequence
from time import perf_counter

from pydantic import BaseModel

from app.api.dependencies import get_sec_answer_writer
from app.core.config import get_settings
from app.core.exceptions import ServiceError
from app.domain.schemas.sec_analyst import SecAnswer
from app.llm.prompts.sec_answer_prompt import ANSWER_PROMPT_VERSION
from evals.sec_questions.models import SecQuestion, load_questions
from evals.sec_questions.passages import load_passages
from evals.sec_questions.run import REPORTS
from evals.sec_questions.scoring import _plain, _states


class AnswerScore(BaseModel):
    case_id: str
    question: str
    expected: str
    reference: str
    in_passages: list[bool]
    cited: list[bool]
    seconds: float
    answer: SecAnswer | None
    error: str | None = None

    @property
    def status_ok(self) -> bool:
        return self.answer is not None and self.answer.status == self.expected


def score_answer(
    question: SecQuestion, passages: Sequence[str], answer: SecAnswer | None, **extra
) -> AnswerScore:
    cited = [source.excerpt for source in answer.sources] if answer else []
    return AnswerScore(
        case_id=question.case_id,
        question=question.question,
        expected=question.expected_status,
        reference=question.reference_answer,
        in_passages=[_stated(passages, f) for f in question.required_evidence],
        cited=[_stated(cited, f) for f in question.required_evidence],
        answer=answer,
        **extra,
    )


def _stated(texts: Sequence[str], fact) -> bool:
    return any(_states(_plain(text), fact) for text in texts)


async def answer_all(questions: Sequence[SecQuestion]) -> list[AnswerScore]:
    writer = get_sec_answer_writer()
    scores = []
    for question in questions:
        bundle = load_passages(question.case_id)
        answer, error, started = None, None, perf_counter()
        try:
            answer = await writer.write(bundle)
        except ServiceError as exc:
            error = str(exc)
        scores.append(
            score_answer(
                question,
                [item.text for item in bundle.excerpts],
                answer,
                seconds=round(perf_counter() - started, 1),
                error=error,
            )
        )
        print(
            f"{question.case_id:26} {answer.status if answer else error} "
            f"(expected {question.expected_status}) {scores[-1].seconds}s",
            flush=True,
        )
    return scores


def totals(scores: Sequence[AnswerScore]) -> dict[str, float | int]:
    answerable = [s for s in scores if s.in_passages]
    declined = [s for s in scores if not s.in_passages]
    return {
        "questions": len(scores),
        "status_as_expected": sum(s.status_ok for s in scores),
        "should_decline": len(declined),
        "declined": sum(s.status_ok for s in declined),
        "answerable": len(answerable),
        "wrongly_declined": sum(
            s.answer is None or s.answer.status == "insufficient_evidence"
            for s in answerable
        ),
        "facts_supplied": sum(sum(s.in_passages) for s in answerable),
        "facts_cited": sum(sum(s.cited) for s in answerable),
        "retried": sum(any("retried" in n for n in _notes(s)) for s in scores),
        "removed": sum(n.startswith("removed") for s in scores for n in _notes(s)),
        "mean_seconds": round(sum(s.seconds for s in scores) / len(scores), 1),
    }


def _notes(score: AnswerScore) -> list[str]:
    return score.answer.notes if score.answer else []


def render(run: dict, scores: Sequence[AnswerScore]) -> str:
    out = [f"# SEC answers: {run['run_id']}", "", f"Model `{run['model']}`.", ""]
    out += [f"- {name}: {value}" for name, value in run["totals"].items()]
    for s in scores:
        mark = "ok" if s.status_ok else "CHECK"
        status = s.answer.status if s.answer else s.error
        out += ["", f"## {s.case_id}: {status} ({mark}, {s.seconds}s)", ""]
        out += [f"**{s.question}**", "", f"Reference: {s.reference}", ""]
        if s.answer is None:
            continue
        for fact in s.answer.facts:
            out.append(f"- {fact.text} {fact.sources}")
        if s.answer.reading:
            out += ["", f"Reading: {s.answer.reading}"]
        if s.answer.missing:
            out += ["", f"Missing: {s.answer.missing}"]
        out += [""] + [
            f"Source {x.number}: {x.form} {x.exhibit or ''} {x.filed}, {x.section}"
            for x in s.answer.sources
        ]
        out += [f"Needed facts supplied {s.in_passages}, cited {s.cited}"]
        out += [f"Note: {note}" for note in s.answer.notes]
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument(
        "--holdout", action="store_true", help="only for the final check"
    )
    parser.add_argument("--case", action="append", help="only these questions")
    args = parser.parse_args()
    if not re.fullmatch(r"[\w.-]+", args.run_id):
        parser.error("--run-id takes letters, digits, dots, dashes and underscores")
    split = "holdout" if args.holdout else "development"
    questions = [
        q
        for q in load_questions()
        if q.split == split and (not args.case or q.case_id in args.case)
    ]
    scores = asyncio.run(answer_all(questions))
    settings = get_settings()
    run = {
        "run_id": args.run_id,
        "split": split,
        "model": settings.sec_analyst_answer_model,
        "prompt": ANSWER_PROMPT_VERSION,
        "totals": totals(scores),
    }
    folder = REPORTS / args.run_id
    folder.mkdir(parents=True, exist_ok=True)
    payload = {**run, "answers": [s.model_dump(mode="json") for s in scores]}
    (folder / "answers.json").write_text(
        json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    (folder / "answers.md").write_text(render(run, scores), encoding="utf-8")
    print(json.dumps(run, indent=1))


if __name__ == "__main__":
    main()
