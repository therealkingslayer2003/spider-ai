"""Offline checks for ticker selection and consolidated RAG reports."""

import json
from pathlib import Path

import pytest

from evals.thesis_rag.catalog import PreparedCorpusCatalog
from evals.thesis_rag.consolidated_report import CorpusRun, write_consolidated_report
from evals.thesis_rag.dataset import DatasetLoader
from evals.thesis_rag.models import RagEvalSummary
from evals.thesis_rag.run import RunOutcome
from evals.thesis_rag.run_all import build_parser, run_all

DATASET = Path(__file__).resolve().parents[2] / "evals/datasets/thesis_rag_gold.jsonl"


def _catalog(tmp_path: Path, *, assets: set[str] | None = None) -> Path:
    dataset = DatasetLoader().load(DATASET)
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "eval.sqlite").touch()
    (tmp_path / "chroma").mkdir()
    scopes = {
        (case.asset, case.issuer_cik, case.as_of)
        for case in dataset.cases
        if assets is None or case.asset in assets
    }
    catalog = PreparedCorpusCatalog.model_validate(
        {
            "dataset_sha256": dataset.manifest.content_sha256,
            "dataset_path": DATASET,
            "db_path": tmp_path / "eval.sqlite",
            "chroma_path": tmp_path / "chroma",
            "default_run_output": tmp_path / "runs",
            "corpora": [
                {
                    "asset": asset,
                    "issuer_cik": cik,
                    "as_of": as_of,
                    "corpus_id": f"corpus-{asset.lower()}",
                    "index_version": f"index-{asset.lower()}",
                    "document_count": 1,
                    "chunk_count": 2,
                }
                for asset, cik, as_of in sorted(scopes)
            ],
        }
    )
    path = tmp_path / "corpora.json"
    path.write_text(catalog.model_dump_json(indent=2), encoding="utf-8")
    return path


@pytest.mark.asyncio
async def test_ticker_run_uses_catalog_defaults_and_selects_one_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = _catalog(tmp_path)
    mapping = tmp_path / "maps" / "ma.json"
    mapping.parent.mkdir()
    mapping.write_text("{}", encoding="utf-8")
    catalog_data = json.loads(catalog.read_text(encoding="utf-8"))
    next(item for item in catalog_data["corpora"] if item["asset"] == "MA")[
        "chunk_mapping"
    ] = "maps/ma.json"
    catalog.write_text(json.dumps(catalog_data), encoding="utf-8")
    calls = []

    async def fake_execute(args):
        calls.append(args)
        run_dir = args.output / "single-run"
        run_dir.mkdir()
        (run_dir / "summary.md").write_text("# Individual report\n")
        summary = RagEvalSummary(
            run_id="single-run",
            case_count=len(args.case_ids),
            check_failures=0,
            metric_status_counts={"scored": 1},
            metric_means={"final_mrr": 0.5},
            metric_counts={"final_mrr": 1},
            mean_timings_ms={},
        )
        return RunOutcome(exit_code=0, run_dir=run_dir, summary=summary)

    monkeypatch.setattr("evals.thesis_rag.run_all.execute_from_args", fake_execute)
    args = build_parser().parse_args(
        [
            "--corpora-catalog",
            str(catalog),
            "--asset",
            "ma",
            "--case",
            "ma_q2_net_revenue",
            "--include-pending",
        ]
    )
    assert await run_all(args) == 0
    assert len(calls) == 1
    assert calls[0].case_ids == ["ma_q2_net_revenue"]
    assert calls[0].db_path == tmp_path / "eval.sqlite"
    assert calls[0].chroma_path == tmp_path / "chroma"
    assert calls[0].corpus_id == "corpus-ma"
    assert calls[0].chunk_mapping == mapping
    reports = list((tmp_path / "runs").glob("*/consolidated.md"))
    assert len(reports) == 1
    assert "[Open report](single-run/summary.md)" in reports[0].read_text()


@pytest.mark.asyncio
async def test_all_runs_consolidate_each_ticker_and_reject_incomplete_catalog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = _catalog(tmp_path)
    calls = []

    async def fake_execute(args):
        calls.append(args)
        run_dir = args.output / args.corpus_id
        run_dir.mkdir()
        (run_dir / "summary.md").write_text("# Individual report\n")
        score = {"corpus-amzn": 0.0, "corpus-ma": 0.5, "corpus-nvda": 1.0}[
            args.corpus_id
        ]
        summary = RagEvalSummary(
            run_id=args.corpus_id,
            case_count=len(args.case_ids),
            check_failures=0,
            metric_status_counts={"scored": len(args.case_ids)},
            metric_means={"final_mrr": score},
            metric_counts={"final_mrr": len(args.case_ids)},
            mean_timings_ms={},
        )
        return RunOutcome(exit_code=0, run_dir=run_dir, summary=summary)

    monkeypatch.setattr("evals.thesis_rag.run_all.execute_from_args", fake_execute)
    args = build_parser().parse_args(
        ["--corpora-catalog", str(catalog), "--all", "--include-pending"]
    )
    assert await run_all(args) == 0
    assert {call.corpus_id for call in calls} == {
        "corpus-amzn",
        "corpus-ma",
        "corpus-nvda",
    }
    report = next((tmp_path / "runs").glob("*/consolidated.json"))
    combined = json.loads(report.read_text())
    assert combined["corpus_count"] == 3
    assert combined["case_result_count"] == 30
    assert combined["metric_counts"]["final_mrr"] == 30
    assert combined["metric_means"]["final_mrr"] == 0.5

    incomplete = _catalog(tmp_path / "partial", assets={"MA"})
    args = build_parser().parse_args(
        ["--corpora-catalog", str(incomplete), "--all", "--include-pending"]
    )
    with pytest.raises(ValueError, match="missing corpus scope"):
        await run_all(args)
    assert len(calls) == 3


def test_consolidation_weights_scored_cases_not_corpus_means(tmp_path: Path) -> None:
    catalog = PreparedCorpusCatalog.model_validate_json(
        _catalog(tmp_path).read_text(encoding="utf-8")
    )
    group_dir = tmp_path / "group"
    group_dir.mkdir()
    runs = []
    for entry, count, score in zip(
        catalog.corpora[:2], (1, 3), (1.0, 0.0), strict=True
    ):
        run_dir = group_dir / entry.asset
        run_dir.mkdir()
        runs.append(
            CorpusRun(
                entry,
                run_dir,
                RagEvalSummary(
                    run_id=entry.asset,
                    case_count=count,
                    check_failures=0,
                    metric_status_counts={"scored": count},
                    metric_means={"final_mrr": score},
                    metric_counts={"final_mrr": count},
                    mean_timings_ms={},
                ),
            )
        )
    report = write_consolidated_report(
        group_dir,
        dataset_version="test-dataset",
        dataset_sha256="a" * 64,
        mode="retrieval",
        selection="all",
        runs=runs,
    )
    assert report.is_file()
    assert "| `final_mrr` | 0.2500 | 4 |" in report.read_text()
