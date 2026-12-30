"""Score today's filing search: ``python -m evals.sec_analyst.run --run-id base``.

Search settings come from ``.env``; override one in the shell to compare setups.
"""

import argparse
import asyncio
import json
import re
from collections.abc import Sequence
from pathlib import Path

from app.composition.filings import get_filing_retrieval_service
from app.composition.sec_analyst import get_sec_analyst_search
from app.core.config import get_settings
from app.filings.schemas import FilingRetrievalRequest
from app.workflows.sec_analyst.prompts.rewording import REWORD_PROMPT_VERSION
from evals.sec_analyst.models import (
    SETS,
    SecQuestion,
    approved_questions,
    corpora_path,
    load_corpora,
    report_folder,
)
from evals.sec_analyst.scoring import QuestionScore, score_question


async def score_all(
    questions: Sequence[SecQuestion],
    top_k: int,
    *,
    reword: bool = False,
    corpora_file: Path,
) -> tuple[str, list[QuestionScore]]:
    service = get_filing_retrieval_service()
    search = get_sec_analyst_search()
    corpora = load_corpora(corpora_file)
    scores = []
    for question in questions:
        request = FilingRetrievalRequest(
            research_id=f"sec-questions-{question.case_id}",
            question=question.question,
            asset=question.asset,
            issuer_cik=question.issuer_cik,
            as_of=question.as_of,
            corpus=corpora[question.filing_set],
            top_k=top_k,
        )
        phrases = await search.reword(request) if reword else []
        _, candidates = await service.retrieve_with_candidates(request)
        bundle = await search.search_wordings(request, phrases)
        score = score_question(question, bundle.excerpts, candidates)
        scores.append(score.model_copy(update={"phrases": phrases}))
    version = search.version + ("+" + REWORD_PROMPT_VERSION if reword else "")
    return version, scores


def totals(scores: Sequence[QuestionScore]) -> dict[str, float | int]:
    return {
        "questions": len(scores),
        "found": sum(s.found for s in scores),
        "complete": sum(s.complete for s in scores),
        "facts_found": sum(
            len({f for p in s.passages for f in p.facts}) for s in scores
        ),
        "facts_needed": sum(len(s.facts) for s in scores),
        "out_of_date": sum(s.out_of_date for s in scores),
        "mrr": round(
            sum(1 / s.first_rank for s in scores if s.first_rank) / len(scores), 3
        ),
        "found_in_candidates": sum(any(s.candidate_ranks) for s in scores),
        "legal_exhibits": sum(s.legal_exhibits for s in scores),
    }


def render(run: dict, scores: Sequence[QuestionScore]) -> str:
    out = [
        f"# SEC questions: {run['run_id']}",
        "",
        f"Split: {run['split']}. Top {run['top_k']}. Ranking: `{run['ranking']}`.",
        "",
        "| Group | Questions | Found | Complete | Out of date | MRR |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    groups = [("All", list(scores))]
    for field in ("asset", "kind"):
        names = dict.fromkeys(getattr(s, field) for s in scores)
        groups += [(n, [s for s in scores if getattr(s, field) == n]) for n in names]
    for name, group in groups:
        t = totals(group)
        out.append(
            f"| {name} | {t['questions']} | {t['found']} | {t['complete']} | "
            f"{t['out_of_date']} | {t['mrr']:.2f} |"
        )
    out += ["", "## Questions"]
    for s in scores:
        verdict = "complete" if s.complete else "found" if s.found else "MISSED"
        out += ["", f"### {s.case_id}: {verdict}", "", s.question, ""]
        out += [f"- Also searched: {phrase}" for phrase in s.phrases]
        for fact, rank in zip(s.facts, s.candidate_ranks, strict=True):
            place = f"candidate {rank}" if rank else "not among the candidates"
            out.append(f"- Needs: {fact} ({place})")
        for p in s.passages:
            mark = f"facts {p.facts}" if p.facts else "outdated" if p.outdated else "-"
            out.append(f"- {p.rank}. [{mark}] {p.source}: {p.text[:200]}")
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument(
        "--holdout",
        action="store_true",
        help="score the held-out questions; only for a final check",
    )
    parser.add_argument("--top-k", type=int)
    parser.add_argument(
        "--reword",
        action="store_true",
        help="also search filing-style phrases written by the local chat model",
    )
    parser.add_argument("--set", choices=SETS, default="v1")
    parser.add_argument("--corpora", type=Path, help="default: the pinned corpora")
    args = parser.parse_args()
    if not re.fullmatch(r"[\w.-]+", args.run_id):
        parser.error("--run-id takes letters, digits, dots, dashes and underscores")
    top_k = args.top_k or get_settings().sec_analyst_top_k
    split = "holdout" if args.holdout else "development"
    questions = [q for q in approved_questions(args.set, split) if q.required_evidence]
    ranking, scores = asyncio.run(
        score_all(
            questions,
            top_k,
            reword=args.reword,
            corpora_file=args.corpora or corpora_path(args.set),
        )
    )
    run = {
        "run_id": args.run_id,
        "set": args.set,
        "split": split,
        "top_k": top_k,
        "ranking": ranking,
        "totals": totals(scores),
    }
    folder = report_folder(args.set, args.run_id)
    folder.mkdir(parents=True, exist_ok=True)
    payload = {**run, "scores": [s.model_dump() for s in scores]}
    (folder / "scores.json").write_text(
        json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    (folder / "report.md").write_text(render(run, scores), encoding="utf-8")
    print(json.dumps(run, indent=1))


if __name__ == "__main__":
    main()
