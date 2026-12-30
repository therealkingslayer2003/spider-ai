"""Run Thesis data preparation and the T1 Asset Overview live, then print T1.

Needs SEC_USER_AGENT and local Ollama (embeddings and the chat model).

    uv run python -m tests.thesis.rag.thesis_overview_cli --asset MA
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from app.composition.thesis import (
    get_thesis_data_preparation_graph,
    get_thesis_overview_graph,
)
from app.core.logging import configure_logging


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset", required=True, help="Ticker or numeric CIK.")
    parser.add_argument("--as-of", type=datetime.fromisoformat, default=None)
    return parser.parse_args()


async def _run(args: argparse.Namespace) -> None:
    configure_logging()
    as_of = args.as_of or datetime.now(UTC)
    asset, research_id = args.asset.upper(), uuid4().hex
    started = perf_counter()
    prepared = await get_thesis_data_preparation_graph().ainvoke(
        {"asset": asset, "research_id": research_id, "as_of": as_of}
    )
    prepared_at = perf_counter()
    output = await get_thesis_overview_graph().ainvoke(
        {
            "asset": asset,
            "research_id": research_id,
            "as_of": as_of,
            "prepared_data": prepared["prepared_data"],
        }
    )
    print(
        json.dumps(
            {
                "seconds": {
                    "data_preparation": round(prepared_at - started, 1),
                    "asset_overview": round(perf_counter() - prepared_at, 1),
                },
                "asset_overview": output["result"].model_dump(mode="json"),
                "cited_evidence": sorted(r.evidence_id for r in output["evidence"]),
                "dropped_claims": output["dropped_claims"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(_run(_arguments()))
