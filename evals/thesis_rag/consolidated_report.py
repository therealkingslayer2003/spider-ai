"""Aggregate independent corpus runs without averaging their averages."""

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from evals.thesis_rag.catalog import PreparedCorpusEntry
from evals.thesis_rag.models import RagEvalSummary


@dataclass(frozen=True)
class CorpusRun:
    entry: PreparedCorpusEntry
    run_dir: Path
    summary: RagEvalSummary


def write_consolidated_report(
    group_dir: Path,
    *,
    dataset_version: str,
    dataset_sha256: str,
    mode: str,
    selection: str,
    runs: list[CorpusRun],
) -> Path:
    if not runs:
        raise ValueError("A consolidated report needs at least one corpus run")
    score_totals: dict[str, float] = defaultdict(float)
    score_counts: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    for run in runs:
        for metric, count in run.summary.metric_counts.items():
            score_totals[metric] += run.summary.metric_means[metric] * count
            score_counts[metric] += count
        statuses.update(run.summary.metric_status_counts)
    means = {name: score_totals[name] / count for name, count in score_counts.items()}
    generated_at = datetime.now(UTC).isoformat()
    result = {
        "dataset_version": dataset_version,
        "dataset_sha256": dataset_sha256,
        "generated_at": generated_at,
        "mode": mode,
        "selection": selection,
        "corpus_count": len(runs),
        "case_result_count": sum(run.summary.case_count for run in runs),
        "unreviewed_cases": sum(run.summary.unreviewed_cases for run in runs),
        "execution_failures": sum(run.summary.execution_failures for run in runs),
        "check_failures": sum(run.summary.check_failures for run in runs),
        "metric_status_counts": dict(statuses),
        "metric_means": means,
        "metric_counts": dict(score_counts),
        "runs": [
            {
                "asset": run.entry.asset,
                "issuer_cik": run.entry.issuer_cik,
                "as_of": run.entry.as_of.isoformat(),
                "corpus_id": run.entry.corpus_id,
                "index_version": run.entry.index_version,
                "run_id": run.summary.run_id,
                "report": str(run.run_dir.relative_to(group_dir) / "summary.md"),
                "summary": run.summary.model_dump(mode="json"),
            }
            for run in runs
        ],
    }
    json_path = group_dir / "consolidated.json"
    markdown_path = group_dir / "consolidated.md"
    json_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    lines = [
        f"# {dataset_version} Thesis RAG Consolidated Report",
        "",
    ]
    if result["unreviewed_cases"]:
        lines.extend(["> **NON-BASELINE / UNREVIEWED DATASET RUN**", ""])
    lines.extend(
        [
            f"- Generated: `{generated_at}`",
            f"- Mode: `{mode}`; selection: `{selection}`",
            f"- Corpora: `{result['corpus_count']}`; "
            f"case results: `{result['case_result_count']}`",
            f"- Unreviewed cases: `{result['unreviewed_cases']}`",
            f"- Execution failures: `{result['execution_failures']}`; "
            f"structural check failures: `{result['check_failures']}`",
            "",
            "## Overall metrics",
            "",
            "Means weight each scored case equally. Unscored metrics are excluded.",
            "",
            "| Metric | Mean | Scored cases |",
            "|---|---:|---:|",
        ]
    )
    if means:
        for name, score in sorted(means.items()):
            lines.append(f"| `{name}` | {score:.4f} | {score_counts[name]} |")
    else:
        lines.append("| Not scored | n/a | 0 |")
    lines.extend(
        [
            "",
            "Metric statuses: "
            + ", ".join(
                f"`{name}` {count}" for name, count in sorted(statuses.items())
            ),
            "",
            "## Corpus runs",
            "",
            "| Asset | As of | Case results | Execution failures | "
            "Check failures | Metric errors | Report |",
            "|---|---|---:|---:|---:|---:|---|",
        ]
    )
    for run in runs:
        report = run.run_dir.relative_to(group_dir) / "summary.md"
        lines.append(
            f"| `{run.entry.asset}` | `{run.entry.as_of.date()}` | "
            f"{run.summary.case_count} | {run.summary.execution_failures} | "
            f"{run.summary.check_failures} | "
            f"{run.summary.metric_status_counts.get('error', 0)} | "
            f"[Open report]({report}) |"
        )
    lines.extend(
        [
            "",
            "## Metrics by corpus",
            "",
            "| Asset | As of | Metric | Mean | Scored cases |",
            "|---|---|---|---:|---:|",
        ]
    )
    for run in runs:
        for name, score in sorted(run.summary.metric_means.items()):
            lines.append(
                f"| `{run.entry.asset}` | `{run.entry.as_of.date()}` | "
                f"`{name}` | {score:.4f} | {run.summary.metric_counts[name]} |"
            )
    if not means:
        lines.append("| Not scored | n/a | n/a | n/a | 0 |")
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return markdown_path
