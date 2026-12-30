"""Write answers for the question set: ``python -m evals.sec_analyst.answers``.

Uses the passages saved by ``evals.sec_analyst.passages``. Code scores what code can
judge: whether the app answered or declined as expected, and whether the cited
passages hold the needed facts. Whether the wording is right is read by a person: the
report puts every answer next to its reference, and ``traces/`` keeps each model call.
"""

import argparse
import asyncio
import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from pydantic import BaseModel

from app.composition.sec_analyst import get_sec_analyst_search, get_sec_answer_writer
from app.core.config import get_settings
from app.core.exceptions import ServiceError
from app.llm.tracing import llm_stage, llm_trace
from app.workflows.sec_analyst.prompts.answer import ANSWER_PROMPT_VERSION
from app.workflows.sec_analyst.schemas import SecAnswer
from evals.sec_analyst.cost import Cost, measured
from evals.sec_analyst.models import (
    SETS,
    SecQuestion,
    approved_questions,
    report_folder,
)
from evals.sec_analyst.passages import load_passages
from evals.sec_analyst.scoring import _plain, _states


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
    # None in runs from before costs were kept.
    cost: Cost | None = None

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


async def answer_all(
    name: str, questions: Sequence[SecQuestion], traces: Path, parallel: int = 1
) -> list[AnswerScore]:
    """``parallel`` above 1 only makes sense for a cloud model."""
    writer = get_sec_answer_writer()
    search = get_sec_analyst_search()
    slots = asyncio.Semaphore(parallel)

    async def one(question: SecQuestion) -> AnswerScore:
        async with slots:
            bundle = load_passages(name, question.case_id)
            # Saved passages may be older than the steps that complete them.
            bundle = await search.complete(bundle)
            answer, error = None, None
            trace = traces / f"{question.case_id}.txt"
            trace.unlink(missing_ok=True)
            with measured() as cost, llm_trace(trace), llm_stage("answer"):
                try:
                    answer = await writer.write(bundle)
                except ServiceError as exc:
                    error = str(exc)
            print(
                f"{question.case_id:26} {answer.status if answer else error} "
                f"(expected {question.expected_status}) {cost.seconds}s",
                flush=True,
            )
            return score_answer(
                question,
                [item.text for item in bundle.excerpts],
                answer,
                seconds=cost.seconds,
                error=error,
                cost=cost,
            )

    return list(await asyncio.gather(*map(one, questions)))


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
        if s.answer.judgement:
            out += [s.answer.judgement, ""]
        for fact in s.answer.facts:
            name = f"**{fact.candidate}:** " if fact.candidate else ""
            out.append(f"- {name}{fact.text} {fact.sources}")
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
    parser.add_argument("--set", choices=SETS, default="v1")
    parser.add_argument("--case", action="append", help="only these questions")
    parser.add_argument(
        "--parallel", type=int, default=1, help="questions at once, for cloud models"
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[\w.-]+", args.run_id):
        parser.error("--run-id takes letters, digits, dots, dashes and underscores")
    split = "holdout" if args.holdout else "development"
    questions = [
        q
        for q in approved_questions(args.set, split)
        if not args.case or q.case_id in args.case
    ]
    folder = report_folder(args.set, args.run_id)
    started = perf_counter()
    scores = asyncio.run(
        answer_all(args.set, questions, folder / "traces", args.parallel)
    )
    settings = get_settings()
    run = {
        "run_id": args.run_id,
        "set": args.set,
        "split": split,
        "model": settings.sec_analyst_answer_model,
        "prompt": ANSWER_PROMPT_VERSION,
        "finished": datetime.now(UTC).isoformat(timespec="seconds"),
        "wall_seconds": round(perf_counter() - started),
        "parallel": args.parallel,
        "settings": {
            "reword_model": settings.sec_analyst_reword_model,
            "embedding_model": settings.ollama_embedding_model,
            "rerank_model": settings.sec_analyst_rerank_model,
            "rerank_candidates": settings.sec_analyst_rerank_candidates,
            "check_figures": settings.sec_analyst_check_figures,
        },
        "totals": totals(scores),
    }
    folder.mkdir(parents=True, exist_ok=True)
    payload = {**run, "answers": [s.model_dump(mode="json") for s in scores]}
    (folder / "answers.json").write_text(
        json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    (folder / "answers.md").write_text(render(run, scores), encoding="utf-8")
    print(json.dumps(run, indent=1))


if __name__ == "__main__":
    main()
