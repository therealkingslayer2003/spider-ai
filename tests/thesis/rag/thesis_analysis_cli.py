"""Run data preparation, T1, T2 expectations, T3 ∥ T4, and the check live.

Prints the catalysts, risks, and the dropped-claim log. Needs SEC_USER_AGENT
and local Ollama.

    uv run python -m tests.thesis.rag.thesis_analysis_cli --asset MA
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from app.composition.thesis import (
    get_thesis_catalysts_graph,
    get_thesis_data_preparation_graph,
    get_thesis_guidance_service,
    get_thesis_overview_graph,
    get_thesis_risks_graph,
)
from app.core.logging import configure_logging
from app.workflows.asset_thesis.consensus.figures import consensus_figures
from app.workflows.asset_thesis.consistency import check_consistency
from app.workflows.asset_thesis.state import merge_evidence


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset", required=True, help="Ticker or numeric CIK.")
    parser.add_argument("--as-of", type=datetime.fromisoformat, default=None)
    return parser.parse_args()


async def _run(args: argparse.Namespace) -> None:
    configure_logging()
    as_of = args.as_of or datetime.now(UTC)
    asset, research_id = args.asset.upper(), uuid4().hex
    base = {"asset": asset, "research_id": research_id, "as_of": as_of}
    timings: dict[str, float] = {}
    started = perf_counter()

    preparation = await get_thesis_data_preparation_graph().ainvoke(dict(base))
    prepared = preparation["prepared_data"]
    overview_output = await get_thesis_overview_graph().ainvoke(
        {**base, "prepared_data": prepared}
    )
    overview = overview_output["result"]
    timings["prep_and_overview"] = perf_counter() - started

    mark = perf_counter()
    figures = consensus_figures(prepared)
    outcome = await get_thesis_guidance_service().extract(
        **base, prepared=prepared, figures=figures
    )
    timings["guidance"] = perf_counter() - mark

    mark = perf_counter()
    analysis_input = {
        **base,
        "prepared_data": prepared,
        "asset_overview": overview,
        "consensus": figures,
        "guidance": outcome.items,
    }
    # Logically parallel, as in the parent graph; one local Ollama serializes it.
    catalysts_output, risks_output = await asyncio.gather(
        get_thesis_catalysts_graph().ainvoke(dict(analysis_input)),
        get_thesis_risks_graph().ainvoke(dict(analysis_input)),
    )
    timings["catalysts_and_risks"] = perf_counter() - mark

    evidence: list = []
    for output in (preparation, overview_output, catalysts_output, risks_output):
        evidence = merge_evidence(evidence, output.get("evidence", []))
    checked = check_consistency(
        catalysts=catalysts_output["result"],
        risks=risks_output["result"],
        evidence=evidence,
        as_of=as_of,
    )
    print(
        json.dumps(
            {
                "seconds": {name: round(value, 1) for name, value in timings.items()},
                "consensus": [figure.model_dump(mode="json") for figure in figures],
                "guidance": [item.model_dump(mode="json") for item in outcome.items],
                "hypothesis": overview.working_hypothesis.statement.text,
                "catalysts": [
                    catalyst.model_dump(mode="json") for catalyst in checked.catalysts
                ],
                "risks": checked.risks.model_dump(mode="json"),
                "dropped_claims": [
                    *overview_output.get("dropped_claims", []),
                    *outcome.notes,
                    *catalysts_output.get("dropped_claims", []),
                    *risks_output.get("dropped_claims", []),
                    *checked.dropped_claims,
                ],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(_run(_arguments()))
