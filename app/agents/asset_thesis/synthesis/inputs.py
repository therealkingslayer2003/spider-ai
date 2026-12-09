"""Render the checked findings and position figures as labeled T5 inputs."""

from dataclasses import dataclass

from app.agents.asset_thesis.evidence import PromptEvidence
from app.agents.asset_thesis.position import PositionMetrics
from app.agents.asset_thesis.state import PreparedThesisData
from app.domain.schemas.asset_thesis import (
    PositionMetric,
    ThesisAssetOverview,
    ThesisCatalyst,
    ThesisEvidence,
    ThesisRisksAndInvalidation,
    ThesisValuation,
)

_MAX_LABELS_PER_LINE = 4
_MAX_LIMITATIONS = 10


@dataclass
class SynthesisInputs:
    text: str
    registry: PromptEvidence


def format_metric_value(metric: PositionMetric) -> str:
    value = metric.value
    if value is None:
        return f"unavailable ({metric.unavailable_reason})"
    if metric.unit == "ratio":
        return f"{value * 100:.1f}%"
    if metric.unit == "USD_per_share":
        return f"${value:,.2f} per share"
    if metric.unit == "shares":
        return f"{value:,.0f} shares"
    for size, word in ((1e9, "billion"), (1e6, "million")):
        if abs(value) >= size:
            return f"${value / size:,.2f} {word}"
    return f"${value:,.0f}"


def render_inputs(
    *,
    prepared: PreparedThesisData,
    overview: ThesisAssetOverview,
    valuation: ThesisValuation,
    metrics: PositionMetrics,
    catalysts: list[ThesisCatalyst],
    risks: ThesisRisksAndInvalidation,
    evidence: list[ThesisEvidence],
) -> SynthesisInputs:
    registry = PromptEvidence()
    records = {record.evidence_id: record for record in evidence}

    def cite(evidence_ids: list[str]) -> str:
        known = [records[e] for e in evidence_ids if e in records]
        labels = registry.add_records(known[:_MAX_LABELS_PER_LINE])
        return f" [{', '.join(labels.values())}]" if labels else ""

    hypothesis = overview.working_hypothesis
    lines = [
        "## Business",
        f"{overview.business_description.text}"
        f"{cite(overview.business_description.evidence_ids)}",
        "",
        f"## Working hypothesis ({hypothesis.status})",
        f"{hypothesis.statement.text}{cite(hypothesis.statement.evidence_ids)}",
        f"Valuation inputs it affects: {', '.join(hypothesis.affected_assumptions)}",
        "Strongest alternative explanation: "
        f"{hypothesis.strongest_alternative_explanation.text}"
        f"{cite(hypothesis.strongest_alternative_explanation.evidence_ids)}",
        "",
        "## Current position figures (computed by code)",
    ]
    for reading, items in metrics.readings().items():
        lines.append(f"### {reading}")
        for metric in items:
            period = (
                f" (period ending {metric.period_end})" if metric.period_end else ""
            )
            lines.append(
                f"- {metric.metric}{period}: {format_metric_value(metric)}"
                f"{cite(metric.evidence_ids)}"
            )

    lines += ["", "## Catalysts (checked)"]
    lines += [
        f"- {c.title} ({c.status}, {c.direction}; inputs: "
        f"{', '.join(c.linked_assumptions) or 'none'}; size: "
        f"{c.exposure.materiality}){cite(c.evidence_ids)}"
        for c in catalysts
    ] or ["- (none)"]
    lines += ["", "## Risks (checked)"]
    lines += [
        f"- {r.observable_risk} (inputs: {', '.join(r.affected_assumptions)}; "
        f"size: {r.exposure.materiality}){cite(r.evidence_ids)}"
        for r in risks.risks
    ] or ["- (none)"]
    lines += ["", "## Thesis gaps"]
    lines += [f"- {gap.text}" for gap in risks.thesis_gaps] or ["- (none)"]

    limitations = list(
        dict.fromkeys(
            [
                *prepared.data_gaps,
                *prepared.coverage.limitations,
                *(claim.text for claim in valuation.limitations),
            ]
        )
    )[:_MAX_LIMITATIONS]
    lines += ["", "## Data and model limitations"]
    lines += [f"- {item}" for item in limitations] or ["- (none recorded)"]
    return SynthesisInputs(text="\n".join(lines), registry=registry)
