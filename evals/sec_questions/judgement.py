"""Questions only an opinion can settle: are the candidates laid out, not one picked?

``python -m evals.sec_questions.judgement --run-id a`` answers the tuning questions; add
``--holdout`` for the companies the prompt was not tuned on. Some questions are traps
that sound like opinions but are settled by a figure ("best-selling product"): their
answer must stay direct. Code counts which kind each answer is and which candidates it
cites; whether they are the strongest ones is for a person to read in ``answers.md``.
"""

import argparse
import asyncio
import json
from collections.abc import Sequence

from app.core.config import get_settings
from app.llm.prompts.sec_answer_prompt import JUDGEMENT_PROMPT_VERSION
from evals.sec_questions.answers import AnswerScore, answer_all, render
from evals.sec_questions.models import (
    DATASETS,
    SecQuestion,
    corpora_path,
    load_questions,
    report_folder,
)
from evals.sec_questions.passages import save_passages

NAME = "judgement"
QUESTIONS = DATASETS / f"sec_questions_{NAME}.jsonl"


def judgement_totals(
    questions: Sequence[SecQuestion], scores: Sequence[AnswerScore]
) -> dict[str, int]:
    named = {s.case_id: bool(s.answer and s.answer.judgement) for s in scores}
    judged = [s for q, s in zip(questions, scores, strict=True) if q.kind == NAME]
    direct = [s for q, s in zip(questions, scores, strict=True) if q.kind != NAME]
    return {
        "judgements": len(judged),
        "judgements_recognised": sum(named[s.case_id] for s in judged),
        "two_candidates_cited": sum(sum(s.cited) >= 2 for s in judged),
        "candidates_in_passages": sum(sum(s.in_passages) for s in judged),
        "candidates_cited": sum(sum(s.cited) for s in judged),
        "settled_by_a_figure": len(direct),
        "kept_direct": sum(not named[s.case_id] and all(s.cited) for s in direct),
    }


async def _run(run_id: str, questions: Sequence[SecQuestion]) -> list[AnswerScore]:
    await save_passages(NAME, questions, corpora_path(NAME))
    return await answer_all(NAME, questions, report_folder(NAME, run_id) / "traces")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--holdout", action="store_true", help="only for the check")
    args = parser.parse_args()
    split = "holdout" if args.holdout else "development"
    questions = [q for q in load_questions(QUESTIONS) if q.split == split]
    scores = asyncio.run(_run(args.run_id, questions))
    run = {
        "run_id": args.run_id,
        "model": get_settings().sec_analyst_answer_model,
        "prompt": JUDGEMENT_PROMPT_VERSION,
        "totals": judgement_totals(questions, scores),
    }
    folder = report_folder(NAME, args.run_id)
    folder.mkdir(parents=True, exist_ok=True)
    payload = {**run, "answers": [s.model_dump(mode="json") for s in scores]}
    (folder / "answers.json").write_text(
        json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    (folder / "answers.md").write_text(render(run, scores), encoding="utf-8")
    print(json.dumps(run, indent=1))


if __name__ == "__main__":
    main()
