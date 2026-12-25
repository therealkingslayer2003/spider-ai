"""Save the passages search returns, so answer runs do not search again.

``python -m evals.sec_questions.passages`` writes one file per question under
``evals/reports/sec_questions/passages`` and keeps the ones already there.
"""

import argparse
import asyncio
from collections.abc import Sequence
from pathlib import Path

from app.api.dependencies import get_sec_analyst_search
from app.core.config import get_settings
from app.domain.schemas.thesis_rag import FilingEvidenceBundle, FilingRetrievalRequest
from evals.sec_questions.models import SecQuestion, load_corpora, load_questions

PASSAGES = Path("evals/reports/sec_questions/passages")


async def save_passages(questions: Sequence[SecQuestion]) -> None:
    PASSAGES.mkdir(parents=True, exist_ok=True)
    search = get_sec_analyst_search()
    corpora = load_corpora()
    for question in questions:
        path = PASSAGES / f"{question.case_id}.json"
        if path.exists():
            continue
        bundle = await search.search(
            FilingRetrievalRequest(
                research_id=f"sec-questions-{question.case_id}",
                question=question.question,
                asset=question.asset,
                issuer_cik=question.issuer_cik,
                as_of=question.as_of,
                corpus=corpora[question.asset],
                top_k=get_settings().sec_analyst_top_k,
            )
        )
        path.write_text(bundle.model_dump_json(indent=1), encoding="utf-8")
        print(question.case_id, len(bundle.excerpts), flush=True)


def load_passages(case_id: str) -> FilingEvidenceBundle:
    path = PASSAGES / f"{case_id}.json"
    return FilingEvidenceBundle.model_validate_json(path.read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--holdout", action="store_true", help="only for the final check"
    )
    split = "holdout" if parser.parse_args().holdout else "development"
    asyncio.run(save_passages([q for q in load_questions() if q.split == split]))


if __name__ == "__main__":
    main()
