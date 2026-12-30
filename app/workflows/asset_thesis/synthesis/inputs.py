"""Render the checked findings, consensus, and position figures as T5 inputs."""

import re
from dataclasses import dataclass

from app.domain.schemas.asset_thesis import (
    ConsensusFigure,
    ConsensusSignal,
    ExpectationStance,
    StanceComparison,
    StanceItemId,
    ThesisAssetOverview,
    ThesisCatalyst,
    ThesisEvidence,
    ThesisMarketExpectations,
    ThesisRisksAndInvalidation,
)
from app.workflows.asset_thesis.baseline import money
from app.workflows.asset_thesis.claim_text import is_speculation
from app.workflows.asset_thesis.consensus.comparison import (
    is_one_off,
    reading_notes,
)
from app.workflows.asset_thesis.consensus.freshness import SCHEDULED_EARNINGS_TITLE
from app.workflows.asset_thesis.evidence import PromptEvidence
from app.workflows.asset_thesis.overview.facts import outside_operations
from app.workflows.asset_thesis.state import PositionMetrics
from app.workflows.asset_thesis.synthesis.metric_text import describe_metric

_MAX_LABELS_PER_LINE = 4
_COST = re.compile(
    r"\b(accru(?:al|ed)\w*|fines?|penalt(?:y|ies)|restructuring|repurchas\w+|"
    r"goodwill)\b",
    re.IGNORECASE,
)
# Code places its own evidence. Left to the model, a signal against its view was
# listed on the wrong side or called light.
_SIDES = {
    "above": "Points above",
    "below": "Points below",
    "in_line": "Points in line",
    None: "Context only",
}


@dataclass
class SynthesisInputs:
    text: str
    registry: PromptEvidence


@dataclass
class Findings:
    """The checked results of the earlier stages that T5 reads."""

    overview: ThesisAssetOverview
    market: ThesisMarketExpectations
    metrics: PositionMetrics
    catalysts: list[ThesisCatalyst]
    risks: ThesisRisksAndInvalidation
    evidence: list[ThesisEvidence]


def render_stance_inputs(
    findings: Findings,
    figure: ConsensusFigure,
    comparison: StanceComparison,
    signals: list[ConsensusSignal],
    revenue_view: ExpectationStance | None = None,
) -> SynthesisInputs:
    """Only what bears on one figure: its signals and the findings linked to it."""
    writer = _Writer(findings)
    metric = figure.item.split("_")[0]
    lines = [
        *writer.business(),
        "",
        "## The consensus figure to judge",
        writer.consensus(figure),
        # A note on how to read the figure gets no labels: a cited line is copied
        # as a fact.
        *(f"  - Note: {line}" for line in reading_notes(comparison, figure)),
    ]
    if revenue_view is not None and revenue_view.stance != "unclear":
        lines.append(
            "- Our view on revenue for the same year: "
            f"{revenue_view.stance.replace('_', ' ')} the consensus".replace(
                "in line the", "in line with the"
            )
            + f", {revenue_view.confidence} confidence."
        )
    lines += ["", "## Computed evidence (already on the scale)"]
    for reading, title in _SIDES.items():
        texts = [s for s in signals if s.reading == reading]
        if texts:
            lines.append(f"### {title}")
            lines += [f"- {s.text}{writer.cite(s.evidence_ids)}" for s in texts]
    if not signals:
        lines.append("- (none could be computed for this figure)")
    lines += ["", "## Business figures (computed by code)"]
    lines += [
        line
        for name in ("business_health", "recent_changes")
        for line in writer.reading(name, only="revenue" if metric == "revenue" else "")
    ]
    lines += [
        "",
        *writer.guidance(),
        "",
        *writer.catalysts(figure.item),
        "",
        *writer.risks(figure.item),
    ]
    return SynthesisInputs("\n".join(lines), writer.registry)


def render_inputs(
    findings: Findings, stances: list[ExpectationStance]
) -> SynthesisInputs:
    """Everything, plus the stances already taken, for the closing summary."""
    writer = _Writer(findings)
    market = findings.market
    lines = [*writer.business(), "", "## Consensus items and our stances"]
    for stance in stances:
        lines.append(writer.consensus(stance.consensus))
        sure = f", {stance.confidence} confidence" if stance.confidence else ""
        lines.append(
            f"  - Our stance: {stance.stance.replace('_', ' ')}{sure}. "
            f"{stance.reasoning.text}{writer.cite(stance.reasoning.evidence_ids)}"
        )
    if not stances:
        lines.append("- (none: no analyst consensus is available)")
    lines += [
        "",
        *writer.guidance(),
        "",
        f"## Consensus freshness ({market.freshness.label})",
        market.freshness.explanation,
        "",
        "## Current position figures (computed by code)",
    ]
    for name in findings.metrics.readings():
        lines += [f"### {name}", *writer.reading(name)]
    lines += ["", *writer.catalysts(), "", *writer.risks()]
    return SynthesisInputs("\n".join(lines), writer.registry)


class _Writer:
    """Renders findings as labelled lines for one prompt."""

    def __init__(self, findings: Findings) -> None:
        self._findings = findings
        self._records = {record.evidence_id: record for record in findings.evidence}
        self.registry = PromptEvidence()

    def cite(self, evidence_ids: list[str]) -> str:
        known = [self._records[e] for e in evidence_ids if e in self._records]
        labels = self.registry.add_records(known[:_MAX_LABELS_PER_LINE])
        return f" [{', '.join(labels.values())}]" if labels else ""

    def business(self) -> list[str]:
        overview = self._findings.overview
        hypothesis = overview.working_hypothesis
        return [
            "## Business",
            f"{overview.business_description.text}"
            f"{self.cite(overview.business_description.evidence_ids)}",
            "",
            f"## Main idea to test ({hypothesis.status}; an inference)",
            f"{hypothesis.statement.text}{self.cite(hypothesis.statement.evidence_ids)}",
            *(
                f"- {'Inference' if is_speculation(fact.text) else 'Fact'}: "
                f"{fact.text}{self.cite(fact.evidence_ids)}"
                for fact in hypothesis.observed_facts
            ),
            "Strongest alternative explanation (an inference): "
            f"{hypothesis.strongest_alternative_explanation.text}",
        ]

    def consensus(self, figure: ConsensusFigure) -> str:
        growth = (
            f", {figure.growth * 100:+.1f}% vs FY{figure.fiscal_year - 1}"
            if figure.growth is not None
            else ""
        )
        return (
            f"- {figure.item} (FY{figure.fiscal_year}): "
            f"{money(figure.average, figure.unit)}{growth}; {figure.analysts} "
            f"analysts, range {money(figure.low, figure.unit)} to "
            f"{money(figure.high, figure.unit)}{self.cite(figure.evidence_ids)}"
        )

    def guidance(self) -> list[str]:
        return ["## Management guidance"] + (
            [
                f"- {g.period}, {g.metric}: {g.statement}"
                + (
                    f" (midpoint {g.vs_consensus * 100:+.1f}% vs consensus)"
                    if g.vs_consensus is not None
                    else ""
                )
                + self.cite(g.evidence_ids)
                for g in self._findings.market.guidance
            ]
            or ["- (none found)"]
        )

    def reading(self, name: str, only: str = "") -> list[str]:
        items = self._findings.metrics.readings()[name]
        values = {metric.metric: metric.value for metric in items}
        operating = values.get("quarter_operating_income_growth_year_over_year")
        lines = []
        for metric in items:
            if only not in metric.metric or (only and metric.unit != "ratio"):
                continue
            if (
                metric.metric == "quarter_net_income_growth_year_over_year"
                and metric.value is not None
                and operating is not None
                and outside_operations(metric.value, operating)
            ):
                lines.append(
                    "- Note: net income growth in the latest quarter is left out; "
                    "items outside operations (a sale, an impairment, or tax) drove it."
                )
                continue
            lines.append(f"- {describe_metric(metric)}{self.cite(metric.evidence_ids)}")
        return lines

    def catalysts(self, item: StanceItemId | None = None) -> list[str]:
        return ["## Catalysts (checked)"] + (
            [
                # The fact leads, because the model copies a finding's first line.
                f"- Fact: {c.disclosed_event}{self.cite(c.evidence_ids)}\n"
                f"  - Possible effect (inference): {c.potential_business_impact}\n"
                f"  - Our tags, never a fact: {c.status}, {c.direction}; "
                f"{_links(c.linked_items, c.exposure.materiality)}"
                for c in self._findings.catalysts
                if item is None
                # The next report is a date, not an argument for either side.
                or (
                    item in c.linked_items
                    and c.title != SCHEDULED_EARNINGS_TITLE
                    and not _only_a_cost(item, c.disclosed_event)
                )
            ]
            or ["- (none)"]
        )

    def risks(self, item: StanceItemId | None = None) -> list[str]:
        lines = ["## Risks (checked)"]
        for r in self._findings.risks.risks:
            if item is not None and (
                item not in r.affected_items or _only_a_cost(item, r.observable_risk)
            ):
                continue
            lines.append(
                f"- Disclosed risk: {r.observable_risk}{self.cite(r.evidence_ids)}"
            )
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
        return lines if len(lines) > 1 else [*lines, "- (none)"]


def _only_a_cost(item: StanceItemId, text: str) -> bool:
    """Charges, fines and accruals were linked to revenue, which they never move."""
    return item.startswith("revenue") and (
        is_one_off(text) or _COST.search(text) is not None
    )


def _links(items: list[StanceItemId], size: str) -> str:
    return f"affects {', '.join(items) or 'no item'}; size {size}"
