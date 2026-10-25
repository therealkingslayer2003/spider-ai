"""Explicit run recording and score-free stage-one summaries."""

import json
from collections import Counter, defaultdict
from pathlib import Path

from pydantic import ValidationError

from evals.thesis_rag.models import (
    MetricStatus,
    RagEvalRunArtifact,
    RagEvalRunManifest,
    RagEvalSummary,
)


class RunRecorder:
    def write(
        self,
        output_root: Path,
        manifest: RagEvalRunManifest,
        artifacts: list[RagEvalRunArtifact],
    ) -> Path:
        if any(artifact.run_id != manifest.run_id for artifact in artifacts):
            raise ValueError("Artifact belongs to another eval run")
        run_dir = output_root / manifest.run_id
        run_dir.mkdir(parents=True, exist_ok=False)
        (run_dir / "manifest.json").write_text(
            manifest.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        with (run_dir / "artifacts.jsonl").open("x", encoding="utf-8") as file:
            for artifact in artifacts:
                file.write(artifact.model_dump_json() + "\n")
        return run_dir


class ReportWriter:
    @classmethod
    def baseline_id(cls, manifest: RagEvalRunManifest, path: Path) -> str:
        baseline, _ = cls._load_baseline(path)
        cls._require_compatible(manifest, baseline)
        return baseline.run_id

    def write(
        self,
        run_dir: Path,
        manifest: RagEvalRunManifest,
        artifacts: list[RagEvalRunArtifact],
        *,
        baseline_dir: Path | None = None,
    ) -> RagEvalSummary:
        baseline_id = None
        metric_deltas: dict[str, float] = {}
        if baseline_dir is not None:
            baseline, old_artifacts = self._load_baseline(baseline_dir)
            self._require_compatible(manifest, baseline)
            baseline_id = baseline.run_id
            metric_deltas = self._metric_deltas(artifacts, old_artifacts)
        statuses: Counter[MetricStatus] = Counter(
            result.status for artifact in artifacts for result in artifact.metrics
        )
        metric_statuses: tuple[MetricStatus, ...] = (
            "scored",
            "not_applicable",
            "error",
            "unimplemented",
        )
        timings: dict[str, list[float]] = defaultdict(list)
        for artifact in artifacts:
            for stage, value in artifact.timings_ms.items():
                timings[stage].append(value)
        summary = RagEvalSummary(
            run_id=manifest.run_id,
            case_count=len(artifacts),
            check_failures=sum(
                result.status == "failed"
                for artifact in artifacts
                for result in artifact.checks
            ),
            metric_status_counts={
                status: statuses[status] for status in metric_statuses
            },
            mean_timings_ms={
                stage: sum(values) / len(values) for stage, values in timings.items()
            },
            baseline_run_id=baseline_id,
            metric_deltas=metric_deltas,
        )
        with (run_dir / "case_results.jsonl").open("x", encoding="utf-8") as file:
            for artifact in artifacts:
                file.write(
                    json.dumps(
                        {
                            "case_id": artifact.case_id,
                            "mode": artifact.mode,
                            "checks": [
                                item.model_dump(mode="json") for item in artifact.checks
                            ],
                            "metrics": [
                                item.model_dump(mode="json")
                                for item in artifact.metrics
                            ],
                            "judges": [
                                item.model_dump(mode="json") for item in artifact.judges
                            ],
                            "timings_ms": artifact.timings_ms,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        (run_dir / "summary.json").write_text(
            summary.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        lines = [
            f"# Thesis RAG evaluation {manifest.run_id}",
            "",
            f"Dataset: `{manifest.configuration.dataset_version}`",
            f"Mode: `{manifest.mode}`; cases: {summary.case_count}",
            f"Structural check failures: {summary.check_failures}",
            "Metrics are not implemented in stage 1; no scores were inferred.",
        ]
        if baseline_id is not None:
            lines.append(f"Compatible baseline: `{baseline_id}`")
            lines.append(f"Scored metric deltas: {metric_deltas or 'none available'}")
        (run_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return summary

    @staticmethod
    def _load_baseline(
        path: Path,
    ) -> tuple[RagEvalRunManifest, list[RagEvalRunArtifact]]:
        try:
            manifest = RagEvalRunManifest.model_validate_json(
                (path / "manifest.json").read_text(encoding="utf-8")
            )
            artifacts = [
                RagEvalRunArtifact.model_validate_json(line)
                for line in (path / "artifacts.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
                if line.strip()
            ]
        except (OSError, ValidationError) as exc:
            raise ValueError(f"Invalid baseline run at {path}: {exc}") from exc
        return manifest, artifacts

    @staticmethod
    def _require_compatible(
        current: RagEvalRunManifest, baseline: RagEvalRunManifest
    ) -> None:
        if (
            current.mode != baseline.mode
            or current.configuration.dataset_sha256
            != baseline.configuration.dataset_sha256
            or current.configuration.corpus != baseline.configuration.corpus
            or current.configuration.top_k != baseline.configuration.top_k
            or set(current.selected_case_ids) != set(baseline.selected_case_ids)
        ):
            raise ValueError("Baseline uses a different dataset, corpus, mode or cases")

    @staticmethod
    def _metric_deltas(
        current: list[RagEvalRunArtifact], baseline: list[RagEvalRunArtifact]
    ) -> dict[str, float]:
        def averages(items: list[RagEvalRunArtifact]) -> dict[str, float]:
            values: dict[str, list[float]] = defaultdict(list)
            for artifact in items:
                for metric in artifact.metrics:
                    if metric.status == "scored" and metric.score is not None:
                        values[metric.metric].append(metric.score)
            return {name: sum(scores) / len(scores) for name, scores in values.items()}

        new, old = averages(current), averages(baseline)
        return {name: new[name] - old[name] for name in new.keys() & old.keys()}
