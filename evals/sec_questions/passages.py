"""Save the passages search returns, so answer runs do not search again.

``python -m evals.sec_questions.passages --set v2`` writes one file per question under
``evals/reports/sec_questions/<set>/passages``, next to the trace of its rewording call,
and keeps the ones already there.
"""

import argparse
import asyncio
from collections.abc import Sequence
from pathlib import Path

from app.api.dependencies import get_sec_analyst_search
from app.core.config import get_settings
from app.domain.schemas.thesis_rag import FilingEvidenceBundle, FilingRetrievalRequest
from app.llm.tracing import llm_stage, llm_trace
from evals.sec_questions.cost import Cost, measured
from evals.sec_questions.models import (
    SETS,
    SecQuestion,
    approved_questions,
    corpora_path,
    load_corpora,
    report_folder,
)


async def save_passages(
    name: str, questions: Sequence[SecQuestion], corpora_file: Path
) -> None:
    folder = report_folder(name, "passages")
    folder.mkdir(parents=True, exist_ok=True)
    search = get_sec_analyst_search()
    corpora = load_corpora(corpora_file)
    for question in questions:
        path = folder / f"{question.case_id}.json"
        if path.exists():
            continue
        request = FilingRetrievalRequest(
            research_id=f"sec-questions-{question.case_id}",
            question=question.question,
            asset=question.asset,
            issuer_cik=question.issuer_cik,
            as_of=question.as_of,
            corpus=corpora[question.filing_set],
            top_k=get_settings().sec_analyst_top_k,
        )
        trace = folder / f"{question.case_id}.trace.txt"
        trace.unlink(missing_ok=True)
        with measured() as cost, llm_trace(trace), llm_stage("reword"):
            bundle = await search.search(request)
        path.write_text(bundle.model_dump_json(indent=1), encoding="utf-8")
        _cost_path(name, question.case_id).write_text(
            cost.model_dump_json(), encoding="utf-8"
        )
        print(question.case_id, len(bundle.excerpts), cost.seconds, flush=True)


def load_passages(name: str, case_id: str) -> FilingEvidenceBundle:
    path = report_folder(name, "passages") / f"{case_id}.json"
    return FilingEvidenceBundle.model_validate_json(path.read_text(encoding="utf-8"))


def load_search_cost(name: str, case_id: str) -> Cost | None:
    """None for passages saved before costs were kept."""
    path = _cost_path(name, case_id)
    if not path.exists():
        return None
    return Cost.model_validate_json(path.read_text(encoding="utf-8"))


def _cost_path(name: str, case_id: str) -> Path:
    return report_folder(name, "passages") / f"{case_id}.cost.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--holdout", action="store_true", help="only for the final check"
    )
    parser.add_argument("--set", choices=SETS, default="v1")
    args = parser.parse_args()
    split = "holdout" if args.holdout else "development"
    questions = approved_questions(args.set, split)
    asyncio.run(save_passages(args.set, questions, corpora_path(args.set)))


if __name__ == "__main__":
    main()
