"""Render the checked findings, consensus, and position figures as T5 inputs."""

from dataclasses import dataclass

from app.agents.asset_thesis.baseline import money
from app.agents.asset_thesis.evidence import PromptEvidence
from app.agents.asset_thesis.state import PositionMetrics, PreparedThesisData
from app.domain.schemas.asset_thesis import (
    PositionMetric,
    ThesisAssetOverview,
    ThesisCatalyst,
    ThesisEvidence,
    ThesisMarketExpectations,
    ThesisRisksAndInvalidation,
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
    if metric.unit == "rate_difference":
        return f"{value * 100:+.1f} percentage points"
    if metric.unit == "multiple":
        return f"{value:.2f}x"
    if metric.unit == "count":
        return f"{value:g}"
    if metric.unit == "USD_per_share":
        return f"${value:,.2f} per share"
    if metric.unit == "shares":
        return f"{value:,.0f} shares"
    return money(value, "USD")


def render_inputs(
    *,
    prepared: PreparedThesisData,
    overview: ThesisAssetOverview,
    market: ThesisMarketExpectations,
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
        f"Consensus items it affects: {', '.join(hypothesis.affected_items)}",
        "Strongest alternative explanation: "
        f"{hypothesis.strongest_alternative_explanation.text}"
        f"{cite(hypothesis.strongest_alternative_explanation.evidence_ids)}",
        "",
        "## Consensus items (take one stance on each)",
    ]
    for figure in market.consensus:
        growth = (
            f", {figure.growth * 100:+.1f}% vs FY{figure.fiscal_year - 1}"
            if figure.growth is not None
            else ""
        )
        lines.append(
            f"- {figure.item} (FY{figure.fiscal_year}): "
            f"{money(figure.average, figure.unit)}{growth}; {figure.analysts} "
            f"analysts, range {money(figure.low, figure.unit)} to "
            f"{money(figure.high, figure.unit)}{cite(figure.evidence_ids)}"
        )
    if not market.consensus:
        lines.append("- (none: return an empty stances list)")
    lines += ["", "## Management guidance"]
    lines += [
        f"- {g.period}, {g.metric}: {g.statement}"
        + (
            f" (midpoint {g.vs_consensus * 100:+.1f}% vs consensus)"
            if g.vs_consensus is not None
            else ""
        )
        + cite(g.evidence_ids)
        for g in market.guidance
    ] or ["- (none found)"]
    lines += [
        "",
        f"## Consensus freshness ({market.freshness.label})",
        market.freshness.explanation,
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
        f"- {c.title} ({c.status}, {c.direction}; items: "
        f"{', '.join(c.linked_items) or 'none'}; size: "
        f"{c.exposure.materiality}){cite(c.evidence_ids)}"
        for c in catalysts
    ] or ["- (none)"]
    lines += ["", "## Risks (checked)"]
    for r in risks.risks:
        lines.append(
            f"- {r.observable_risk} (items: {', '.join(r.affected_items)}; "
            f"size: {r.exposure.materiality}){cite(r.evidence_ids)}"
        )
        lines += [
            f"  - watch: {s.signal} ({s.where.form}"
            + (f" item {s.where.item}" if s.where.item else "")
            + ")"
            for s in r.invalidation_signals
        ]
    if not risks.risks:
        lines.append("- (none)")
    lines += ["", "## Thesis gaps"]
    lines += [f"- {gap.text}" for gap in risks.thesis_gaps] or ["- (none)"]
    limitations = list(
        dict.fromkeys(
            [
                *prepared.data_gaps,
                *prepared.coverage.limitations,
                *market.limitations,
            ]
        )
    )[:_MAX_LIMITATIONS]
    lines += ["", "## Data limitations"]
    lines += [f"- {item}" for item in limitations] or ["- (none recorded)"]
    return SynthesisInputs(text="\n".join(lines), registry=registry)
