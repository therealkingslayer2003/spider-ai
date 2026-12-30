"""Run the full Thesis graph on frozen inputs and score E1 behaviour.

Uses the production stages from the composition root, without persistence, so
eval runs never enter the app's saved research. Each run is saved with the
full text of the filing chunks it cites, so the E2 judge can work offline.

    uv run python -m evals.thesis.run \
        --freeze evals/datasets/thesis_v1_freeze_2026-12-17.json
    uv run python -m evals.thesis.run --freeze ... --ticker MA --run-id smoke
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from app.composition.shared import get_database
from app.composition.thesis import (
    get_thesis_catalysts_graph,
    get_thesis_data_preparation_graph,
    get_thesis_freshness_policy,
    get_thesis_guidance_service,
    get_thesis_overview_graph,
    get_thesis_risks_graph,
    get_thesis_synthesis_service,
    thesis_prompt_versions,
)
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.domain.schemas.asset_thesis import AssetThesisRequest, StockAssetThesis
from app.infrastructure.db.filing_metadata_repository import SqlFilingMetadataRepository
from app.llm.tracing import llm_trace
from app.workflows.asset_thesis.consensus import THESIS_METHOD_VERSION
from app.workflows.asset_thesis.evidence import filing_evidence_id
from app.workflows.asset_thesis.graph import AssetThesisGraph
from evals.thesis.behaviour import check_run, render_markdown, summarize
from evals.thesis.freeze import fingerprint, load_cases
from evals.thesis.models import REPORTS, FreezeManifest, RunArtifact


def build_graph() -> AssetThesisGraph:
    """The production graph, minus persistence."""
    return AssetThesisGraph(
        data_preparation=get_thesis_data_preparation_graph(),
        asset_overview=get_thesis_overview_graph(),
        catalysts=get_thesis_catalysts_graph(),
        risks=get_thesis_risks_graph(),
        guidance=get_thesis_guidance_service(),
        synthesis=get_thesis_synthesis_service(),
        freshness_policy=get_thesis_freshness_policy(),
    )


async def filing_texts(thesis: StockAssetThesis) -> dict[str, str]:
    prefix = filing_evidence_id("")
    ids = [
        r.evidence_id[len(prefix) :]
        for r in thesis.sources_and_evidence
        if r.kind == "filing"
    ]
    chunks = await SqlFilingMetadataRepository(get_database()).get_chunks(ids)
    return {filing_evidence_id(c.chunk_id): c.text for c in chunks}


async def run_case(
    graph: AssetThesisGraph,
    ticker: str,
    expect: str,
    frozen_print: str | None,
    as_of: datetime,
    trace_path: Path | None = None,
) -> RunArtifact:
    research_id = uuid4().hex
    started_at, started = datetime.now(UTC), perf_counter()
    common = dict(
        ticker=ticker,
        expect=expect,
        as_of=as_of,
        research_id=research_id,
        model=get_settings().ollama_chat_model,
        prompt_versions=thesis_prompt_versions(),
        method_version=THESIS_METHOD_VERSION,
        started_at=started_at,
        frozen_fingerprint=frozen_print,
        trace_file=str(trace_path) if trace_path else None,
    )
    try:
        with llm_trace(trace_path):
            state = await graph.ainvoke(
                {
                    "request": AssetThesisRequest(asset=ticker, asset_type="stock"),
                    "research_id": research_id,
                    "as_of": as_of,
                }
            )
    except Exception as exc:
        return RunArtifact(
            **common,
            seconds=perf_counter() - started,
            status="failed",
            error=f"{type(exc).__name__}: {exc}",
        )
    thesis = state.get("final_response")
    if thesis is None:
        return RunArtifact(
            **common,
            seconds=perf_counter() - started,
            status="failed",
            error=state.get("error") or "The graph returned no thesis.",
            dropped_claims=list(state.get("dropped_claims", [])),
        )
    return RunArtifact(
        **common,
        seconds=perf_counter() - started,
        status="completed",
        inputs_fingerprint=fingerprint(state["prepared_data"]),
        thesis=thesis,
        dropped_claims=list(state.get("dropped_claims", [])),
        evidence_texts=await filing_texts(thesis),
    )


def write_behaviour(run_dir: Path) -> None:
    runs = [
        RunArtifact.model_validate_json(path.read_text())
        for path in sorted((run_dir / "runs").glob("*.json"))
    ]
    order = {c.ticker: i for i, c in enumerate(load_cases())}
    runs.sort(key=lambda r: order.get(r.ticker, len(order)))
    min_analysts = get_settings().thesis_stance_min_analysts
    report = summarize([check_run(r, min_analysts=min_analysts) for r in runs])
    (run_dir / "behaviour.json").write_text(report.model_dump_json(indent=2) + "\n")
    (run_dir / "behaviour.md").write_text(render_markdown(report))


async def _main(args: argparse.Namespace) -> None:
    configure_logging()
    manifest = FreezeManifest.model_validate_json(Path(args.freeze).read_text())
    run_dir = REPORTS / (args.run_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
    (run_dir / "runs").mkdir(parents=True, exist_ok=True)
    (run_dir / "run.json").write_text(
        json.dumps(
            {
                "freeze": args.freeze,
                "as_of": manifest.as_of.isoformat(),
                "model": get_settings().ollama_chat_model,
                "prompt_versions": thesis_prompt_versions(),
                "method_version": THESIS_METHOD_VERSION,
            },
            indent=2,
        )
        + "\n"
    )
    frozen = {c.ticker: c for c in manifest.cases}
    graph = build_graph()
    for case in load_cases(tickers=args.ticker):
        path = run_dir / "runs" / f"{case.ticker}.json"
        if path.exists() and not args.rerun:
            continue
        frozen_case = frozen.get(case.ticker)
        # Every LLM call of the run, with the model's reasoning, as plain text.
        trace = run_dir / "traces" / f"{case.ticker}.txt"
        trace.unlink(missing_ok=True)  # traces append; a rerun starts afresh
        artifact = await run_case(
            graph,
            case.ticker,
            case.expect,
            frozen_case.fingerprint if frozen_case else None,
            manifest.as_of,
            trace,
        )
        path.write_text(artifact.model_dump_json(indent=2) + "\n")
        print(
            f"{case.ticker}: {artifact.status} in {artifact.seconds:.0f}s"
            + (f" ({artifact.error[:160]})" if artifact.error else ""),
            flush=True,
        )
    write_behaviour(run_dir)
    print(f"wrote {run_dir / 'behaviour.md'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", required=True, help="Freeze manifest path.")
    parser.add_argument("--ticker", action="append", help="Repeat to limit cases.")
    parser.add_argument("--run-id", help="Report folder name; resumes if it exists.")
    parser.add_argument("--rerun", action="store_true", help="Redo saved cases.")
    asyncio.run(_main(parser.parse_args()))


if __name__ == "__main__":
    main()
