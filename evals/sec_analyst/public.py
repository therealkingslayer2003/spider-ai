"""Test sets taken from FinanceBench and SECQUE, two public benchmarks.

``python -m evals.sec_analyst.public --set financebench build`` downloads the pinned
benchmark and joins it with our notes,
``evals/datasets/sec_questions_<set>.notes.jsonl``.
The notes say which questions fit the SEC analyst, the date each is asked, the filing
sentences that hold its answer, and any correction. The joined file stays in ``data/``:
FinanceBench may not be redistributed for commercial use, so git holds only its IDs.

``... --set financebench index`` indexes the filings the app itself would pick on each
date. It downloads them from the SEC and takes a minute or two per filing set.
"""

import argparse
import asyncio
import json
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Literal

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict

from app.composition.filings import get_filing_ingestion_service
from app.composition.shared import get_sec_client
from app.filings.corpus_selector import SecFilingCorpusSelector
from evals.sec_analyst.models import (
    DATASETS,
    PUBLIC_DATA,
    PUBLIC_SETS,
    NeededFact,
    SecQuestion,
    corpora_path,
    dataset_path,
)

_HUB = "https://huggingface.co/datasets"
_FILES = {
    "financebench": (
        f"{_HUB}/PatronusAI/financebench/resolve/"
        "e04404e3a97f69f79c14d42f24981a1c9c3bcd18",
        ("financebench_merged.jsonl",),
    ),
    "secque": (
        f"{_HUB}/nogabenyoash/SecQue/resolve/894196b8764a9326be8d51d5689b63e68462dae2",
        tuple(
            f"SECQUE_benchmark_{kind}.jsonl"
            for kind in ("Analysis", "Comparison", "Ratio", "Risk")
        ),
    ),
}
_FIELDS = {
    "financebench": ("financebench_id", "question", "answer"),
    "secque": ("QID", "Question", "ground_truth_answer"),
}


class PublicNote(BaseModel):
    """What we add to one benchmark question."""

    model_config = ConfigDict(extra="forbid")

    source_id: str
    case_id: str
    asset: str
    issuer_cik: str
    filings: str
    as_of: AwareDatetime
    kind: Literal["lookup", "cause", "what_if"]
    # Only where the benchmark itself is wrong; the reason is in reviewer_note.
    corrected_question: str | None = None
    corrected_answer: str | None = None
    required_evidence: list[NeededFact]
    reviewer_note: str | None = None
    review_status: Literal["pending_manual_review", "approved"]


def notes_path(name: str) -> Path:
    return DATASETS / f"sec_questions_{name}.notes.jsonl"


def load_notes(name: str) -> list[PublicNote]:
    lines = notes_path(name).read_text(encoding="utf-8").splitlines()
    return [PublicNote.model_validate_json(line) for line in lines if line.strip()]


def join(name: str, notes: list[PublicNote], rows: list[dict]) -> list[SecQuestion]:
    """The benchmark's own words, except where a note corrects them."""
    id_field, question_field, answer_field = _FIELDS[name]
    by_id = {row[id_field]: row for row in rows}
    return [
        SecQuestion(
            case_id=note.case_id,
            asset=note.asset,
            issuer_cik=note.issuer_cik,
            filings=note.filings,
            as_of=note.as_of,
            # Never tuned on: the first run is the score.
            split="holdout",
            kind=note.kind,
            question=note.corrected_question
            or by_id[note.source_id][question_field].strip(),
            expected_status="answered",
            reference_answer=note.corrected_answer
            or by_id[note.source_id][answer_field].strip(),
            required_evidence=note.required_evidence,
            outdated_evidence=[],
            reviewer_note=note.reviewer_note,
            review_status=note.review_status,
        )
        for note in notes
    ]


def download(name: str) -> list[dict]:
    base, filenames = _FILES[name]
    folder = PUBLIC_DATA / name
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    for filename in filenames:
        path = folder / filename
        if not path.exists():
            response = httpx.get(f"{base}/{filename}", follow_redirects=True)
            path.write_bytes(response.raise_for_status().content)
        lines = path.read_text(encoding="utf-8").split("\n")
        rows += [json.loads(line) for line in lines if line.strip()]
    return rows


def build(name: str) -> None:
    questions = join(name, load_notes(name), download(name))
    dataset_path(name).write_text(
        "".join(q.model_dump_json() + "\n" for q in questions), encoding="utf-8"
    )
    print(f"{name}: {len(questions)} questions in {dataset_path(name)}")


async def index(name: str, only: list[str] | None) -> None:
    path = corpora_path(name)
    built = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    sets: dict[str, tuple[str, str, datetime]] = {
        note.filings: (note.asset, note.issuer_cik, note.as_of)
        for note in load_notes(name)
    }
    sec = get_sec_client()
    selector = SecFilingCorpusSelector(sec, get_filing_ingestion_service())
    for key, (asset, cik, as_of) in sets.items():
        if key not in only if only else key in built:
            continue
        started = time.perf_counter()
        selection = await selector.prepare(
            asset=asset,
            cik=cik,
            as_of=as_of,
            filings=await sec.submissions(cik, as_of),
        )
        manifest = selection.manifest
        if manifest is None or manifest.index_version is None:
            raise ValueError(f"{key} was not indexed: {selection.gaps}")
        built[key] = {
            "corpus_id": manifest.corpus_id,
            "index_version": manifest.index_version,
        }
        path.write_text(json.dumps(built, indent=2) + "\n", encoding="utf-8")
        print(
            f"{key}: {len(manifest.documents)} documents, "
            f"{time.perf_counter() - started:.0f}s {selection.gaps or ''}",
            flush=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", choices=PUBLIC_SETS, required=True)
    parser.add_argument("step", choices=("build", "index"))
    parser.add_argument("--filings", action="append", help="index only these again")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    if args.step == "build":
        build(args.set)
    else:
        asyncio.run(index(args.set, args.filings))


if __name__ == "__main__":
    main()
