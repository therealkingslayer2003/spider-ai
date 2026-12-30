"""Freeze the Thesis inputs of every dataset company at one as_of.

Data preparation runs twice per company at the same as_of: the first run
fetches and stores whatever it needs, the second must reuse exactly the stored
rows. Matching fingerprints prove the inputs replay identically, so later eval
runs differ only in what the harness changes. The production tools already
reuse stored rows by as_of; the eval adds no evaluation-mode branch.

Pick an as_of after the close and run this within an hour before it, so the
expectations snapshot and the earnings calendar are observed on that day:

    uv run python -m evals.thesis.freeze --as-of 2026-12-17T16:30:00-05:00
"""

import argparse
import asyncio
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from app.composition.thesis import get_thesis_data_preparation_graph
from app.core.logging import configure_logging
from app.workflows.asset_thesis.consensus.figures import consensus_figures
from app.workflows.asset_thesis.state import PreparedThesisData
from evals.thesis.models import DATASET, CompanyCase, FreezeManifest, FrozenCase


def load_cases(path: Path = DATASET, tickers: list[str] | None = None):
    cases = [
        CompanyCase.model_validate_json(line)
        for line in path.read_text().splitlines()
        if line.strip()
    ]
    if tickers:
        wanted = {t.upper() for t in tickers}
        cases = [c for c in cases if c.ticker in wanted]
    return cases


def fingerprint(prepared: PreparedThesisData) -> str:
    return hashlib.sha256(prepared.model_dump_json().encode()).hexdigest()[:16]


async def prepare(ticker: str, as_of: datetime) -> PreparedThesisData:
    output = await get_thesis_data_preparation_graph().ainvoke(
        {"asset": ticker, "research_id": f"freeze-{ticker}", "as_of": as_of}
    )
    return output["prepared_data"]


async def freeze_case(ticker: str, as_of: datetime) -> FrozenCase:
    try:
        first = await prepare(ticker, as_of)
        replay = await prepare(ticker, as_of)
    except Exception as exc:  # recorded per company; TSM is expected to fail
        return FrozenCase(
            ticker=ticker, status="failed", error=f"{type(exc).__name__}: {exc}"
        )
    prints = fingerprint(first), fingerprint(replay)
    return FrozenCase(
        ticker=ticker,
        status="frozen" if prints[0] == prints[1] else "drifted",
        fingerprint=prints[1],
        corpus_id=first.filings_index.corpus_id if first.filings_index else None,
        consensus_items=len(consensus_figures(first)),
        data_gaps=list(first.data_gaps),
    )


async def _main(args: argparse.Namespace) -> None:
    configure_logging()
    as_of = datetime.fromisoformat(args.as_of)
    if as_of.utcoffset() is None:
        raise SystemExit("--as-of needs a timezone")
    output = Path(args.output or f"evals/datasets/thesis_v1_freeze_{as_of.date()}.json")
    previous = (
        FreezeManifest.model_validate_json(output.read_text())
        if output.exists()
        else None
    )
    if previous and previous.as_of != as_of:
        raise SystemExit(f"{output} was frozen at {previous.as_of}; use another file")
    cases = {c.ticker: c for c in (previous.cases if previous else [])}
    for case in load_cases(tickers=args.ticker):
        frozen = await freeze_case(case.ticker, as_of)
        cases[case.ticker] = frozen
        print(json.dumps(frozen.model_dump(exclude={"data_gaps"})), flush=True)
    manifest = FreezeManifest(
        as_of=as_of,
        created_at=previous.created_at if previous else datetime.now(UTC),
        cases=[cases[c.ticker] for c in load_cases() if c.ticker in cases],
    )
    output.write_text(manifest.model_dump_json(indent=2) + "\n")
    print(f"wrote {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", required=True, help="ISO time with timezone.")
    parser.add_argument("--ticker", action="append", help="Repeat to limit cases.")
    parser.add_argument("--output", help="Manifest path (default by as_of date).")
    asyncio.run(_main(parser.parse_args()))


if __name__ == "__main__":
    main()
