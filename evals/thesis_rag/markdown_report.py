"""Human-readable view of a saved Thesis RAG evaluation run."""

from collections.abc import Mapping
from html import escape

from app.domain.schemas.asset_thesis import ThesisClaim
from app.domain.schemas.thesis_rag import FilingEvidenceExcerpt
from evals.thesis_rag.models import (
    RagEvalCase,
    RagEvalRunArtifact,
    RagEvalRunManifest,
    RagEvalSummary,
)


def build_markdown_report(
    manifest: RagEvalRunManifest,
    summary: RagEvalSummary,
    artifacts: list[RagEvalRunArtifact],
    cases: list[RagEvalCase] | None = None,
) -> str:
    """Render aggregate scores and case evidence without changing saved artifacts."""
    config = manifest.configuration
    case_by_id = {case.case_id: case for case in cases or []}
    lines = [f"# {config.dataset_version} Thesis RAG Evaluation Report", ""]
    if summary.unreviewed_cases:
        lines.extend(["> **NON-BASELINE / UNREVIEWED DATASET RUN**", ""])
    lines.extend(
        [
            f"- Run: `{manifest.run_id}`",
            f"- Generated: `{manifest.created_at.isoformat()}`",
            f"- Git commit: `{config.code_revision or 'unavailable'}`",
            f"- Mode: `{manifest.mode}`",
            f"- Corpus: `{config.corpus.corpus_id}`",
            f"- Index version: `{config.corpus.index_version}`",
            f"- Generation model: `{config.generation_model}`",
            f"- Judge model: `{config.judge_model or 'not run'}`",
            f"- Ragas: `{config.ragas_version}`; "
            f"judge rubric: `{config.rubric_version}`",
            f"- Cases: `{summary.case_count}`; "
            f"unreviewed: `{summary.unreviewed_cases}`",
            f"- Check failures: `{summary.check_failures}`; "
            f"execution failures: `{summary.execution_failures}`",
            "- Estimated generation tokens: "
            f"input `{summary.prompt_tokens_estimated}`; "
            f"output `{summary.output_tokens_estimated}`",
            "",
            "## Aggregate metrics",
            "",
            "Only scored cases contribute to each mean. "
            "An unavailable score is not zero.",
            "",
            "| Metric | Mean | Scored cases |",
            "|---|---:|---:|",
        ]
    )
    if summary.metric_means:
        for name, value in sorted(summary.metric_means.items()):
            lines.append(f"| `{name}` | {value:.4f} | {summary.metric_counts[name]} |")
    else:
        lines.append("| Not scored | n/a | 0 |")
    lines.extend(
        [
            "",
            "Metric statuses: "
            + ", ".join(
                f"`{status}` {count}"
                for status, count in summary.metric_status_counts.items()
            ),
            "",
            "## Breakdown",
            "",
            "| Issuer or task | Metric | Mean |",
            "|---|---|---:|",
        ]
    )
    if summary.breakdowns:
        for group, metrics in sorted(summary.breakdowns.items()):
            for name, value in sorted(metrics.items()):
                lines.append(f"| {_cell(group)} | `{name}` | {value:.4f} |")
    else:
        lines.append("| Not scored | n/a | n/a |")
    lines.extend(
        ["", "## Mean stage latency", "", "| Stage | Milliseconds |", "|---|---:|"]
    )
    if summary.mean_timings_ms:
        for stage, value in sorted(summary.mean_timings_ms.items()):
            lines.append(f"| `{stage}` | {value:.1f} |")
    else:
        lines.append("| Not recorded | n/a |")
    if summary.baseline_run_id:
        lines.extend(
            [
                "",
                "## Compatible baseline",
                "",
                f"Run: `{summary.baseline_run_id}`. Deltas are current minus baseline.",
                "",
                "| Metric | Delta | Regression |",
                "|---|---:|---|",
            ]
        )
        for name, delta in sorted(summary.metric_deltas.items()):
            lines.append(
                f"| `{name}` | {delta:+.4f} | "
                f"{'yes' if name in summary.regressions else 'no'} |"
            )
        if not summary.metric_deltas:
            lines.append("| No comparable scored cases | n/a | n/a |")
    if summary.clean_noisy_deltas:
        lines.extend(
            [
                "",
                "## Noisy minus clean",
                "",
                "| Metric | Delta |",
                "|---|---:|",
            ]
        )
        for name, delta in sorted(summary.clean_noisy_deltas.items()):
            lines.append(f"| `{name}` | {delta:+.4f} |")
    lines.extend(["", "## Cases", ""])
    for artifact in artifacts:
        _append_case(lines, artifact, case_by_id.get(artifact.case_id))
    return "\n".join(lines).rstrip() + "\n"


def _append_case(
    lines: list[str], artifact: RagEvalRunArtifact, case: RagEvalCase | None
) -> None:
    heading = artifact.case_id
    if artifact.variant != "standard":
        heading += f" ({artifact.variant})"
    lines.extend(
        [
            f"### {heading}",
            "",
            f"- Asset: `{artifact.request.asset}`; task: `{artifact.task}`",
            f"- Review status: `{case.review_status if case else 'not supplied'}`",
            f"- Expected status: `{case.expected_status if case else 'not supplied'}`",
            f"- As of: `{artifact.request.as_of.isoformat()}`",
            f"- Execution error: {_cell(artifact.execution_error)}",
            "",
            "**Question**",
            "",
            *_quote(artifact.request.question),
            "",
        ]
    )
    if case and case.reference_answer:
        lines.extend(["**Reference answer**", "", *_quote(case.reference_answer), ""])
    _append_retrieval(lines, artifact)
    lines.extend(["#### Core LLM output", ""])
    if artifact.generation_result is None:
        lines.extend(["No validated generation output was produced.", ""])
    else:
        answer = artifact.generation_result.answer
        lines.extend([f"- Status: `{answer.status}`", ""])
        if answer.answer:
            _append_claim(lines, "Answer", answer.answer)
        for field in (
            "supported_claims",
            "interpretations",
            "assumptions",
            "uncertainties",
            "missing_data",
        ):
            claims: list[ThesisClaim] = getattr(answer, field)
            if claims:
                lines.extend([f"**{field.replace('_', ' ').title()}**", ""])
                for claim in claims:
                    _append_claim(lines, None, claim)
    lines.extend(["#### Evidence shown to the model", ""])
    context = artifact.packed_context
    if context is None:
        lines.extend(["No packed generation context in this mode or failed run.", ""])
    else:
        budget = context.budget
        lines.extend(
            [
                f"- Prompt tokens: `{budget.prompt_tokens_estimated}` "
                f"({budget.count_kind}); input limit: `{budget.input_limit_tokens}`",
                f"- Included chunks: `{len(context.included_chunk_ids)}`; "
                f"excluded: `{len(context.excluded_chunk_ids)}`",
                "",
            ]
        )
        _append_excerpts(lines, context.citations)
    lines.extend(
        [
            "#### Deterministic checks",
            "",
            "| Check | Status | Reason |",
            "|---|---|---|",
        ]
    )
    if artifact.checks:
        for check in artifact.checks:
            lines.append(
                f"| `{check.check}` | `{check.status}` | {_cell(check.reason)} |"
            )
    else:
        lines.append("| Not run | n/a | none |")
    lines.extend(
        [
            "",
            "#### Metric scores",
            "",
            "| Metric | Status | Score | Mode | Reason |",
            "|---|---|---:|---|---|",
        ]
    )
    if artifact.metrics:
        for metric in artifact.metrics:
            score = f"{metric.score:.4f}" if metric.score is not None else "n/a"
            lines.append(
                f"| `{metric.metric}` | `{metric.status}` | {score} | "
                f"{_cell(metric.mode)} | {_cell(metric.reason)} |"
            )
    else:
        lines.append("| Not run | n/a | n/a | none | none |")
    lines.extend(
        [
            "",
            "#### Semantic judge findings",
            "",
            "| Judge | Status | Claim field | Verdict | Evidence | Reason |",
            "|---|---|---|---|---|---|",
        ]
    )
    if artifact.judges:
        for judge in artifact.judges:
            if judge.findings:
                for finding in judge.findings:
                    lines.append(
                        f"| `{judge.judge}` | `{judge.status}` | "
                        f"`{finding.field_path}` | `{finding.verdict}` | "
                        f"{_cell(', '.join(finding.evidence_ids))} | "
                        f"{_cell(finding.reason)} |"
                    )
            else:
                lines.append(
                    f"| `{judge.judge}` | `{judge.status}` | n/a | n/a | "
                    f"n/a | {_cell(judge.reason)} |"
                )
    else:
        lines.append("| Not run | n/a | n/a | n/a | n/a | none |")
    if artifact.timings_ms:
        lines.extend(
            [
                "",
                "Stage latency: "
                + ", ".join(
                    f"`{stage}` {duration:.1f} ms"
                    for stage, duration in sorted(artifact.timings_ms.items())
                ),
            ]
        )
    lines.append("")


def _append_retrieval(lines: list[str], artifact: RagEvalRunArtifact) -> None:
    lines.extend(["#### Retrieval ranking", ""])
    if artifact.mode == "fixed_context":
        lines.extend(["Retrieval was skipped for this fixed-context case.", ""])
        return
    hybrid = bool(
        artifact.retrieval_result
        and artifact.retrieval_result.ranking_version.startswith("hybrid-")
    )
    lines.extend(
        [
            (
                "**Hybrid candidates** (distance shown only for dense matches)"
                if hybrid
                else "**Dense candidates** (lower distance is closer)"
            ),
            "",
        ]
    )
    candidates = artifact.candidate_results or []
    if candidates:
        lines.extend(["| Rank | Chunk ID | Distance |", "|---:|---|---:|"])
        for item in candidates:
            distance = (
                f"{item.retrieval_distance:.4f}"
                if item.retrieval_distance is not None
                else "n/a"
            )
            lines.append(f"| {item.rank} | `{item.chunk_id}` | {distance} |")
    else:
        lines.append("No dense candidates were recorded.")
    lines.extend(["", "**Final results**", ""])
    final = artifact.retrieval_result.excerpts if artifact.retrieval_result else []
    if final:
        lines.extend(
            [
                "| Rank | Chunk ID | Distance | Section | Excerpt preview |",
                "|---:|---|---:|---|---|",
            ]
        )
        for item in final:
            distance = (
                f"{item.retrieval_distance:.4f}"
                if item.retrieval_distance is not None
                else "n/a"
            )
            section = " > ".join(item.source.section_path) or "unlabelled section"
            lines.append(
                f"| {item.rank} | `{item.chunk_id}` | {distance} | "
                f"{_cell(section)} | {_cell(_preview(item.text, limit=160))} |"
            )
    else:
        lines.append("No final retrieval results were recorded.")
    lines.append("")


def _append_claim(lines: list[str], label: str | None, claim: ThesisClaim) -> None:
    if label:
        lines.extend([f"**{label}**", ""])
    lines.extend(_quote(claim.text))
    evidence_ids = ", ".join(f"`{item}`" for item in claim.evidence_ids) or "none"
    lines.append(f"Evidence IDs: {evidence_ids}")
    lines.append("")


def _append_excerpts(
    lines: list[str], excerpts: Mapping[str, FilingEvidenceExcerpt]
) -> None:
    for citation_id, excerpt in excerpts.items():
        source = excerpt.source
        section = " > ".join(source.section_path) or "unlabelled section"
        lines.extend(
            [
                f"- `{citation_id}` · `{source.form}` · published "
                f"`{source.published_at.date()}` · period "
                f"`{source.report_period_end or 'not stated'}` · "
                f"{_cell(section)}",
                f"  - Chunk: `{excerpt.chunk_id}`; "
                f"locator: `{_cell(source.source_locator)}`",
                f"  - Preview: {_cell(_preview(excerpt.text))}",
            ]
        )
    if not excerpts:
        lines.append("No evidence survived context packing.")
    lines.append("")


def _preview(value: str, *, limit: int = 240) -> str:
    collapsed = " ".join(value.split())
    return collapsed if len(collapsed) <= limit else collapsed[: limit - 1] + "…"


def _cell(value: str | None) -> str:
    if not value:
        return "none"
    return escape(" ".join(value.split())).replace("|", "\\|")


def _quote(value: str) -> list[str]:
    return [f"> {escape(line)}" for line in value.splitlines() or [""]]
