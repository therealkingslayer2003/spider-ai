"""Run data preparation, T1, and T2 valuation live; print the valuation summary.

Needs SEC_USER_AGENT and local Ollama.

    uv run python -m tests.rag.thesis_valuation_cli --asset MA
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from app.api.dependencies import (
    get_thesis_data_preparation_graph,
    get_thesis_overview_graph,
    get_thesis_valuation_service,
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
    prepared = (
        await get_thesis_data_preparation_graph().ainvoke(
            {"asset": asset, "research_id": research_id, "as_of": as_of}
        )
    )["prepared_data"]
    overview = (
        await get_thesis_overview_graph().ainvoke(
            {
                "asset": asset,
                "research_id": research_id,
                "as_of": as_of,
                "prepared_data": prepared,
            }
        )
    )["result"]
    overview_at = perf_counter()
    outcome = await get_thesis_valuation_service().value(prepared, overview)
    valuation = outcome.valuation
    print(
        json.dumps(
            {
                "seconds": {
                    "prep_and_overview": round(overview_at - started, 1),
                    "valuation": round(perf_counter() - overview_at, 1),
                },
                "hypothesis": overview.working_hypothesis.model_dump(mode="json"),
                "conclusion": outcome.conclusion,
                "valuation": valuation.model_dump(
                    mode="json", exclude={"historical_base"}
                ),
                "notes": outcome.notes,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(_run(_arguments()))
