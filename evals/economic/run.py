"""Write economic theses for frozen companies with a chosen model.

    OLLAMA_CHAT_MODEL=qwen3.5 uv run python -m evals.economic.run --run-id q MA
    uv run python -m evals.economic.run --run-id sonnet --relay MA ETSY
    uv run python -m evals.economic.run --run-id c1 --chains split --relay NVDA

Runs are saved outside the app's research: evals never persist a thesis.
"""

import argparse
import asyncio
import traceback
from datetime import datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from app.composition.thesis import (
    _copying_client,
    build_chain_thesis_graph,
    build_economic_thesis_graph,
    get_economic_thesis_graph,
)
from app.core.logging import configure_logging
from app.llm.ollama_client import OllamaChatClient
from app.llm.tracing import llm_trace
from app.workflows.asset_thesis.economic.graph import EconomicThesisGraph
from evals.economic.relay import RelayChatClient
from evals.economic.render import render
from evals.economic.render_chains import render_chains

REPORTS = Path("evals/reports/economic")
AS_OF = "2026-12-17T16:30:00-05:00"


async def run_one(
    ticker: str, graph: EconomicThesisGraph, as_of: datetime, out: Path
) -> None:
    started = perf_counter()
    try:
        with llm_trace(out / f"{ticker}.trace.txt"):
            state = await graph.ainvoke(
                {"asset": ticker, "research_id": uuid4().hex, "as_of": as_of}
            )
    except Exception:
        (out / f"{ticker}.error.txt").write_text(traceback.format_exc())
        print(f"{ticker}: failed, see {ticker}.error.txt", flush=True)
        return
    thesis = state.get("chain_thesis") or state["thesis"]
    page = render_chains(thesis) if "chain_thesis" in state else render(thesis)
    (out / f"{ticker}.json").write_text(thesis.model_dump_json(indent=2))
    (out / f"{ticker}.md").write_text(page)
    (out / f"{ticker}.notes.txt").write_text("\n".join(state["notes"]) + "\n")
    print(f"{ticker}: done in {perf_counter() - started:.0f}s", flush=True)


async def main(args: argparse.Namespace) -> None:
    configure_logging()
    out = REPORTS / args.run_id
    out.mkdir(parents=True, exist_ok=True)
    as_of = datetime.fromisoformat(args.as_of)
    for ticker in args.tickers:
        if args.relay:
            relay = RelayChatClient(
                out / "relay" / ticker, timeout_seconds=args.relay_timeout
            )
            llm = copier = relay
        else:
            llm, copier = OllamaChatClient(), _copying_client()
        if args.chains:
            graph = build_chain_thesis_graph(llm, copier, args.chains)
        elif args.relay:
            graph = build_economic_thesis_graph(llm, copier)
        else:
            graph = get_economic_thesis_graph()
        await run_one(ticker, graph, as_of, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tickers", nargs="+")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--as-of", default=AS_OF)
    parser.add_argument("--relay", action="store_true")
    parser.add_argument("--chains", choices=["single", "split"])
    parser.add_argument("--relay-timeout", type=float, default=3600)
    asyncio.run(main(parser.parse_args()))
