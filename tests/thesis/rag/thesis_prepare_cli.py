"""Run Thesis data preparation live and print coverage, gaps, and eligibility.

Needs SEC_USER_AGENT and local Ollama embeddings. Writes to the configured
application stores (SQLite, raw filings, Chroma), like a real run.

    uv run python -m tests.thesis.rag.thesis_prepare_cli --asset MA
    uv run python -m tests.thesis.rag.thesis_prepare_cli --asset MA \
        --as-of 2026-07-02T22:00:00Z
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime

from app.composition.thesis import get_thesis_data_preparation_graph
from app.core.logging import configure_logging


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset", required=True, help="Ticker or numeric CIK.")
    parser.add_argument(
        "--as-of",
        type=datetime.fromisoformat,
        default=None,
        help="Timezone-aware research cutoff; defaults to now.",
    )
    return parser.parse_args()


async def _run(args: argparse.Namespace) -> None:
    configure_logging()
    as_of = args.as_of or datetime.now(UTC)
    if as_of.utcoffset() is None:
        raise SystemExit("--as-of must include a timezone, e.g. 2026-07-02T22:00:00Z")
    output = await get_thesis_data_preparation_graph().ainvoke(
        {"asset": args.asset.upper(), "research_id": "cli", "as_of": as_of}
    )
    prepared = output["prepared_data"]
    quote = prepared.market_data.quote if prepared.market_data else None
    summary = {
        "as_of": as_of.isoformat(),
        "entity": prepared.entity.model_dump() if prepared.entity else None,
        "corpus": prepared.filings_index.model_dump()
        if prepared.filings_index
        else None,
        "fiscal_year_ends": [
            str(end)
            for end in (
                prepared.financials.fiscal_year_ends if prepared.financials else []
            )
        ],
        "quote": quote.model_dump(mode="json", exclude={"evidence"}) if quote else None,
        "valuation_eligibility": prepared.valuation_eligibility,
        "ineligibility_reason": prepared.ineligibility_reason,
        "coverage": prepared.coverage.model_dump(mode="json"),
        "data_gaps": prepared.data_gaps,
        "evidence_records": len(output["evidence"]),
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    asyncio.run(_run(_arguments()))
