"""Run selected prepared Thesis RAG corpora and report across assets."""

import argparse
import asyncio
from pathlib import Path
from uuid import uuid4

from app.core.logging import configure_logging
from evals.asset_snapshot.config import get_eval_settings
from evals.thesis_rag.catalog import load_catalog, resolve_catalog_path
from evals.thesis_rag.consolidated_report import CorpusRun, write_consolidated_report
from evals.thesis_rag.dataset import DatasetLoader
from evals.thesis_rag.run import execute_from_args


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, help="defaults to the prepared catalog")
    parser.add_argument(
        "--corpora-catalog",
        type=Path,
        default=get_eval_settings().eval_rag_corpora_root / "corpora.json",
    )
    parser.add_argument("--output", type=Path, help="overrides catalog run output")
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument(
        "--asset", action="append", help="ticker to evaluate; repeatable"
    )
    selection.add_argument("--all", action="store_true", help="every prepared ticker")
    parser.add_argument("--case", action="append", dest="case_ids")
    parser.add_argument(
        "--mode",
        choices=("retrieval", "fixed_context", "end_to_end"),
        default="retrieval",
    )
    parser.add_argument("--include-pending", action="store_true")
    parser.add_argument("--top-k", type=int)
    parser.add_argument("--chunk-mapping-root", type=Path)
    parser.add_argument("--judge-model")
    parser.add_argument("--judge-base-url")
    return parser


async def run_all(args: argparse.Namespace) -> int:
    catalog_path = args.corpora_catalog.expanduser().resolve()
    catalog = load_catalog(catalog_path)
    dataset_path = args.dataset or (
        resolve_catalog_path(catalog_path, catalog.dataset_path)
        if catalog.dataset_path
        else Path("evals/datasets/thesis_rag_gold.jsonl")
    )
    dataset = DatasetLoader().load(dataset_path)
    if catalog.dataset_sha256 != dataset.manifest.content_sha256:
        raise ValueError("Prepared corpora belong to another gold dataset")
    selected_assets = {asset.upper() for asset in args.asset or []}
    known_assets = {case.asset.upper() for case in dataset.cases}
    if selected_assets - known_assets:
        raise ValueError(
            f"Unknown ticker(s): {', '.join(sorted(selected_assets - known_assets))}"
        )
    if args.all and args.case_ids:
        raise ValueError("--all evaluates every eligible case; use --asset with --case")
    requested = [
        case
        for case in dataset.cases
        if args.all or case.asset.upper() in selected_assets
    ]
    if args.case_ids:
        requested_ids = set(args.case_ids)
        available_ids = {case.case_id for case in requested}
        if requested_ids - available_ids:
            raise ValueError("--case must name cases in the selected ticker(s)")
        requested = [case for case in requested if case.case_id in requested_ids]
    eligible = [
        case
        for case in requested
        if case.review_status == "approved"
        or (args.include_pending and case.review_status == "pending_manual_review")
    ]
    if not eligible:
        raise ValueError(
            "No eligible cases; use --include-pending for provisional cases"
        )
    requested_scopes = {
        (case.asset.upper(), case.issuer_cik, case.as_of) for case in eligible
    }
    entries = [entry for entry in catalog.corpora if entry.scope in requested_scopes]
    missing_scopes = requested_scopes - {entry.scope for entry in entries}
    if missing_scopes:
        missing_assets = ", ".join(sorted({scope[0] for scope in missing_scopes}))
        raise ValueError(f"Prepare the missing corpus scope(s): {missing_assets}")
    if args.all:
        catalog_scopes = {entry.scope for entry in catalog.corpora}
        dataset_scopes = {
            (case.asset.upper(), case.issuer_cik, case.as_of)
            for case in dataset.cases
            if case.review_status != "rejected"
        }
        if catalog_scopes != dataset_scopes:
            raise ValueError(
                "--all needs a catalog covering every dataset ticker/scope"
            )
    db_path = resolve_catalog_path(catalog_path, catalog.db_path)
    chroma_path = resolve_catalog_path(catalog_path, catalog.chroma_path)
    if not db_path.is_file() or not chroma_path.is_dir():
        raise ValueError("Catalog SQL or Chroma store is missing; run prepare first")
    output_root = (
        args.output.expanduser().resolve()
        if args.output
        else resolve_catalog_path(
            catalog_path, catalog.default_run_output or Path("runs")
        )
    )
    group_dir = output_root / uuid4().hex
    group_dir.mkdir(parents=True, exist_ok=False)
    runs: list[CorpusRun] = []
    failed = False
    for entry in entries:
        case_ids = [
            case.case_id
            for case in eligible
            if entry.scope == (case.asset.upper(), case.issuer_cik, case.as_of)
        ]
        mapping_path = (
            args.chunk_mapping_root / f"{entry.asset.lower()}.json"
            if args.chunk_mapping_root
            else resolve_catalog_path(catalog_path, entry.chunk_mapping)
            if entry.chunk_mapping
            else None
        )
        selected_args = argparse.Namespace(
            dataset=dataset_path,
            manifest=None,
            mode=args.mode,
            case_ids=case_ids,
            include_pending=args.include_pending,
            validate_only=False,
            output=group_dir,
            db_path=db_path,
            chroma_path=chroma_path,
            corpus_id=entry.corpus_id,
            index_version=entry.index_version,
            top_k=args.top_k,
            chunk_mapping=mapping_path,
            noise_variants=None,
            judge_model=args.judge_model,
            judge_base_url=args.judge_base_url,
            baseline=None,
        )
        outcome = await execute_from_args(selected_args)
        if outcome.run_dir is None or outcome.summary is None:
            raise RuntimeError("Corpus execution did not write an evaluation report")
        runs.append(CorpusRun(entry, outcome.run_dir, outcome.summary))
        failed = outcome.exit_code != 0 or failed
    selection = "all" if args.all else ", ".join(sorted(selected_assets))
    report = write_consolidated_report(
        group_dir,
        dataset_version=dataset.manifest.dataset_version,
        dataset_sha256=dataset.manifest.content_sha256,
        mode=args.mode,
        selection=selection,
        runs=runs,
    )
    print(f"Consolidated report: {report}")
    return 1 if failed else 0


def main() -> int:
    configure_logging()
    return asyncio.run(run_all(build_parser().parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
