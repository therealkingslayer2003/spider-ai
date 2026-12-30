"""Render the checked findings, consensus, and position figures as T5 inputs."""

from dataclasses import dataclass

from app.domain.schemas.asset_thesis import (
    StanceComparison,
    StanceItemId,
    ThesisAssetOverview,
    ThesisCatalyst,
    ThesisEvidence,
    ThesisMarketExpectations,
    ThesisRisksAndInvalidation,
)
from app.workflows.asset_thesis.baseline import money
from app.workflows.asset_thesis.consensus.comparison import (
    ADJUSTED_EPS,
    NO_COMPARISON,
    describe,
)
from app.workflows.asset_thesis.evidence import PromptEvidence
from app.workflows.asset_thesis.state import PositionMetrics
from app.workflows.asset_thesis.synthesis.metric_text import describe_metric

_MAX_LABELS_PER_LINE = 4


@dataclass
class SynthesisInputs:
    text: str
    registry: PromptEvidence


def render_inputs(
    *,
    overview: ThesisAssetOverview,
    market: ThesisMarketExpectations,
    comparisons: dict[StanceItemId, StanceComparison],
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
        f"## Main idea to test ({hypothesis.status}; an inference)",
        f"{hypothesis.statement.text}{cite(hypothesis.statement.evidence_ids)}",
        *(
            f"- Fact: {fact.text}{cite(fact.evidence_ids)}"
            for fact in hypothesis.observed_facts
        ),
        f"Consensus items it affects: {', '.join(hypothesis.affected_items)}",
        "Strongest alternative explanation (an inference): "
        f"{hypothesis.strongest_alternative_explanation.text}",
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
        comparison = comparisons.get(figure.item)
        if comparison is not None:
            lines += [
                # A note on how to read the item gets no labels: a cited line is
                # copied as a fact.
                f"  - Note: {line}"
                if line == ADJUSTED_EPS or line.startswith(NO_COMPARISON)
                else f"  - {line}{cite(comparison.evidence_ids)}"
                for line in describe(comparison, figure)
            ]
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
            lines.append(f"- {describe_metric(metric)}{cite(metric.evidence_ids)}")
    lines += ["", "## Catalysts (checked)"]
    lines += [
        # The fact leads, because the model copies a finding's first line.
        f"- Fact: {c.disclosed_event}{cite(c.evidence_ids)}\n"
        f"  - Possible effect (inference): {c.potential_business_impact}\n"
        f"  - Our tags, never a fact: {c.status}, {c.direction}; "
        f"{_links(c.linked_items, c.exposure.materiality)}"
        for c in catalysts
    ] or ["- (none)"]
    lines += ["", "## Risks (checked)"]
    for r in risks.risks:
        lines.append(f"- Disclosed risk: {r.observable_risk}{cite(r.evidence_ids)}")
        if r.potential_impact:
            lines.append(f"  - Possible effect (inference): {r.potential_impact}")
        lines.append(
            "  - Our tags, never a fact: "
            f"{_links(r.affected_items, r.exposure.materiality)}"
        )
        lines += [
            f"  - watch: {s.signal} ({s.where.form}"
            + (f" item {s.where.item}" if s.where.item else "")
            + ")"
            for s in r.invalidation_signals
        ]
    if not risks.risks:
        lines.append("- (none)")
    return SynthesisInputs(text="\n".join(lines), registry=registry)


def _links(items: list[StanceItemId], size: str) -> str:
    return f"affects {', '.join(items) or 'no item'}; size {size}"
