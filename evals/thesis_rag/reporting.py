"""Lossless run recording and transparent scored/unscored summaries."""

import json
from collections import Counter, defaultdict
from pathlib import Path

from pydantic import ValidationError

from evals.thesis_rag.markdown_report import build_markdown_report
from evals.thesis_rag.models import (
    MetricStatus,
    RagEvalCase,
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
        if {artifact.case_id for artifact in artifacts} != set(
            manifest.selected_case_ids
        ):
            raise ValueError("Artifacts do not cover the selected eval cases")
        keys = [(artifact.case_id, artifact.variant) for artifact in artifacts]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate case/context variant in eval run")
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
        cases: list[RagEvalCase] | None = None,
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
        scores: dict[str, list[float]] = defaultdict(list)
        case_by_id = {case.case_id: case for case in cases or []}
        breakdown: dict[str, dict[str, list[float]]] = defaultdict(
            lambda: defaultdict(list)
        )
        by_variant = {
            (artifact.case_id, artifact.variant): artifact for artifact in artifacts
        }
        noise_changes: dict[str, list[float]] = defaultdict(list)
        for case_id, variant in by_variant:
            if variant != "clean" or (case_id, "noisy") not in by_variant:
                continue
            clean = by_variant[(case_id, "clean")]
            noisy = by_variant[(case_id, "noisy")]
            clean_scores = {
                m.metric: m.score for m in clean.metrics if m.status == "scored"
            }
            noisy_scores = {
                m.metric: m.score for m in noisy.metrics if m.status == "scored"
            }
            for name in clean_scores.keys() & noisy_scores.keys():
                clean_score = clean_scores[name]
                noisy_score = noisy_scores[name]
                if clean_score is not None and noisy_score is not None:
                    noise_changes[name].append(noisy_score - clean_score)
        for artifact in artifacts:
            for stage, value in artifact.timings_ms.items():
                timings[stage].append(value)
            for metric in artifact.metrics:
                if metric.duration_ms is not None:
                    timings[f"metric:{metric.metric}"].append(metric.duration_ms)
                if metric.status == "scored" and metric.score is not None:
                    scores[metric.metric].append(metric.score)
                    case = case_by_id.get(artifact.case_id)
                    if case is not None:
                        breakdown[f"issuer:{case.asset}"][metric.metric].append(
                            metric.score
                        )
                        breakdown[f"task:{case.task}"][metric.metric].append(
                            metric.score
                        )
            for judge in artifact.judges:
                if judge.duration_ms is not None:
                    timings[f"judge:{judge.judge}"].append(judge.duration_ms)
        summary = RagEvalSummary(
            run_id=manifest.run_id,
            case_count=len(artifacts),
            check_failures=sum(
                result.status == "failed"
                for artifact in artifacts
                for result in artifact.checks
            ),
            execution_failures=sum(
                artifact.execution_error is not None for artifact in artifacts
            ),
            metric_status_counts={
                status: statuses[status] for status in metric_statuses
            },
            mean_timings_ms={
                stage: sum(values) / len(values) for stage, values in timings.items()
            },
            baseline_run_id=baseline_id,
            metric_deltas=metric_deltas,
            regressions={
                name: delta for name, delta in metric_deltas.items() if delta < 0
            },
            metric_means={
                name: sum(values) / len(values) for name, values in scores.items()
            },
            metric_counts={name: len(values) for name, values in scores.items()},
            breakdowns={
                group: {
                    name: sum(values) / len(values) for name, values in metrics.items()
                }
                for group, metrics in breakdown.items()
            },
            prompt_tokens_estimated=sum(
                artifact.generation_result.estimated_prompt_tokens
                for artifact in artifacts
                if artifact.generation_result
            ),
            output_tokens_estimated=sum(
                artifact.generation_result.estimated_output_tokens
                for artifact in artifacts
                if artifact.generation_result
            ),
            unreviewed_cases=sum(
                case_by_id[case_id].review_status != "approved"
                for case_id in {artifact.case_id for artifact in artifacts}
                if case_id in case_by_id
            ),
            clean_noisy_deltas={
                name: sum(values) / len(values)
                for name, values in noise_changes.items()
            },
        )
        with (run_dir / "case_results.jsonl").open("x", encoding="utf-8") as file:
            for artifact in artifacts:
                file.write(
                    json.dumps(
                        {
                            "case_id": artifact.case_id,
                            "execution_error": artifact.execution_error,
                            "mode": artifact.mode,
                            "variant": artifact.variant,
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
        (run_dir / "summary.md").write_text(
            build_markdown_report(manifest, summary, artifacts, cases), encoding="utf-8"
        )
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
            or current.configuration.judge_model != baseline.configuration.judge_model
            or current.configuration.judge_base_url
            != baseline.configuration.judge_base_url
            or current.configuration.rubric_version
            != baseline.configuration.rubric_version
            or current.configuration.ragas_version
            != baseline.configuration.ragas_version
            or current.configuration.factual_correctness_mode
            != baseline.configuration.factual_correctness_mode
            or current.configuration.settings.get("noise_variant_digest")
            != baseline.configuration.settings.get("noise_variant_digest")
            or current.configuration.settings.get("chunk_mapping_sha256")
            != baseline.configuration.settings.get("chunk_mapping_sha256")
            or any(
                current.configuration.settings.get(key)
                != baseline.configuration.settings.get(key)
                for key in (
                    "ragas_metric_set",
                    "judge_num_ctx",
                    "judge_num_predict",
                    "judge_reasoning",
                    "factual_correctness_input_version",
                    "factual_decomposition_prompt_version",
                    "statement_generator_prompt_version",
                    "nli_alignment_version",
                    "context_recall_reference_version",
                    "context_precision_prompt_version",
                    "context_precision_reference_version",
                    "context_recall_prompt_version",
                )
            )
        ):
            raise ValueError(
                "Baseline uses a different dataset, corpus, mapping, mode or cases"
            )

    @staticmethod
    def _metric_deltas(
        current: list[RagEvalRunArtifact], baseline: list[RagEvalRunArtifact]
    ) -> dict[str, float]:
        def scored(
            items: list[RagEvalRunArtifact],
        ) -> dict[str, dict[tuple[str, str], float]]:
            values: dict[str, dict[tuple[str, str], float]] = defaultdict(dict)
            for artifact in items:
                for metric in artifact.metrics:
                    if metric.status == "scored" and metric.score is not None:
                        values[metric.metric][(artifact.case_id, artifact.variant)] = (
                            metric.score
                        )
            return values

        new, old = scored(current), scored(baseline)
        return {
            name: sum(new[name][key] - old[name][key] for key in new[name])
            / len(new[name])
            for name in new.keys() & old.keys()
            if new[name] and new[name].keys() == old[name].keys()
        }
