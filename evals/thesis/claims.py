"""Turn a saved thesis into judgeable claims, each with its rendered sources.

A claim is one generated sentence or field plus the evidence it cites, marked as
a fact (its sources must state it) or an inference (it must follow from them).
Code-built text (fallback sentences, limitations, the scheduled earnings
catalyst) is not a model claim and is skipped. Sources are rendered as the
generator saw them: the full filing chunk, the Company Facts value, or the
code-computed figures that cite a market or expectations record.
"""

from collections.abc import Iterator

from pydantic import BaseModel

from app.domain.schemas.asset_thesis import (
    CompanyFactEvidence,
    FilingEvidence,
    GuidanceItem,
    MarketCalendarEvidence,
    StockAssetThesis,
    ThesisClaim,
)
from app.workflows.asset_thesis.consensus.comparison import describe
from app.workflows.asset_thesis.consensus.freshness import SCHEDULED_EARNINGS_TITLE
from evals.thesis.models import Claim, RunArtifact

# Sentences code writes when it removes a generated one; never judged.
CODE_WRITTEN = (
    "The computed figures are listed below",
    "No stance was given for this figure",
    "The generated reasoning was removed by a code check",
)


# Fields the model fills with its own reasoning.
_INFERENCE_FIELDS = (
    "working_hypothesis.statement",
    "strongest_alternative_explanation",
    ".potential_business_impact",
    ".potential_impact",
    ".reasoning",
    ".inference",
    ".effect",
)


def extract_claims(run: RunArtifact) -> list[Claim]:
    thesis = run.thesis
    if thesis is None:
        return []
    sources = _SourceRenderer(thesis, run.evidence_texts)
    claims = []
    for section, path, text, evidence_ids, context in _claim_fields(thesis):
        if text.startswith(CODE_WRITTEN):
            continue
        evidence = {e: sources.render(e) for e in evidence_ids}
        claims.append(
            Claim(
                claim_id=f"{run.ticker}:{path}",
                ticker=run.ticker,
                section=section,
                kind="inference" if path.endswith(_INFERENCE_FIELDS) else "fact",
                text=text,
                evidence_ids=evidence_ids,
                evidence=evidence | context,
            )
        )
    return claims


def _claim_fields(
    thesis: StockAssetThesis,
) -> Iterator[tuple[str, str, str, list[str], dict[str, str]]]:
    """(section, path, text, cited IDs, code context the claim is about)."""

    def claim(section: str, path: str, value: ThesisClaim, context=None):
        return section, path, value.text, list(value.evidence_ids), context or {}

    overview = thesis.asset_overview
    yield claim(
        "overview", "asset_overview.business_description", overview.business_description
    )
    for i, item in enumerate(overview.main_economic_drivers):
        yield claim("overview", f"asset_overview.main_economic_drivers[{i}]", item)
    for i, item in enumerate(overview.historical_financial_context):
        yield claim(
            "overview", f"asset_overview.historical_financial_context[{i}]", item
        )
    hypothesis = overview.working_hypothesis
    yield claim(
        "overview", "asset_overview.working_hypothesis.statement", hypothesis.statement
    )
    yield claim(
        "overview",
        "asset_overview.working_hypothesis.strongest_alternative_explanation",
        hypothesis.strongest_alternative_explanation,
    )
    for i, item in enumerate(hypothesis.observed_facts):
        yield claim(
            "overview", f"asset_overview.working_hypothesis.observed_facts[{i}]", item
        )
    for i, guidance in enumerate(thesis.market_expectations.guidance):
        yield (
            "guidance",
            f"market_expectations.guidance[{i}]",
            f"{guidance.period}, {guidance.metric}: {guidance.statement}",
            list(guidance.evidence_ids),
            {},
        )
    for i, catalyst in enumerate(thesis.current_catalysts):
        if catalyst.title == SCHEDULED_EARNINGS_TITLE:
            continue
        yield (
            "catalysts",
            f"current_catalysts[{i}]",
            f"{catalyst.title}: {catalyst.disclosed_event}",
            list(catalyst.evidence_ids),
            {},
        )
        yield (
            "catalysts",
            f"current_catalysts[{i}].potential_business_impact",
            catalyst.potential_business_impact,
            list(catalyst.evidence_ids),
            {},
        )
    risks = thesis.thesis_risks_and_invalidation
    for i, risk in enumerate(risks.risks):
        yield (
            "risks",
            f"thesis_risks_and_invalidation.risks[{i}]",
            risk.observable_risk,
            list(risk.evidence_ids),
            {},
        )
        if risk.potential_impact:
            yield (
                "risks",
                f"thesis_risks_and_invalidation.risks[{i}].potential_impact",
                risk.potential_impact,
                list(risk.evidence_ids),
                {},
            )
    for i, gap in enumerate(risks.thesis_gaps):
        yield claim("risks", f"thesis_risks_and_invalidation.thesis_gaps[{i}]", gap)
    summary = thesis.short_thesis_overview
    for i, stance in enumerate(summary.stances):
        # A stance is about its consensus figure, which code attached to it.
        figure = stance.consensus
        context = {
            f"consensus:{figure.item}": (
                f"Analyst consensus (code-placed) for {figure.item}, fiscal year "
                f"{figure.fiscal_year}, {figure.unit}: average={figure.average:g}, "
                f"low={figure.low:g}, high={figure.high:g}, "
                f"analysts={figure.analysts}"
                + (f", growth={figure.growth:g}" if figure.growth is not None else "")
            )
        }
        if stance.comparison is not None:
            context[f"comparison:{figure.item}"] = "Computed by code: " + (
                " ".join(describe(stance.comparison)) or "(no comparison)"
            )
        for signal in stance.signals:
            context[f"signal:{figure.item}:{signal.name}"] = (
                f"Computed by code: {signal.text}"
            )
        for side in ("case_above", "case_below"):
            for j, point in enumerate(getattr(stance, side)):
                path = f"short_thesis_overview.stances[{i}].{side}[{j}]"
                suffix = ".inference" if point.kind == "inference" else ".claim"
                yield claim("stances", path + suffix, point.claim)
                yield (
                    "stances",
                    f"{path}.effect",
                    point.effect,
                    list(point.claim.evidence_ids),
                    context,
                )
        yield claim(
            "stances",
            f"short_thesis_overview.stances[{i}].reasoning",
            stance.reasoning,
            context,
        )
    points = summary.investment_thesis_points
    for i, point in enumerate(points):
        yield claim(
            "synthesis", f"short_thesis_overview.investment_thesis_points[{i}]", point
        )
    if not points:  # Runs saved before the thesis was split into points.
        yield claim(
            "synthesis",
            "short_thesis_overview.investment_thesis",
            summary.investment_thesis,
        )
        for i, item in enumerate(summary.principal_limitations):
            yield claim(
                "synthesis", f"short_thesis_overview.principal_limitations[{i}]", item
            )
    for name in ("business_health", "expectations", "recent_changes", "price_context"):
        reading = getattr(thesis.current_position, name)
        yield claim("position", f"current_position.{name}.summary", reading.summary)


class _SourceRenderer:
    def __init__(self, thesis: StockAssetThesis, texts: dict[str, str]) -> None:
        self._thesis = thesis
        self._texts = texts
        self._records = {r.evidence_id: r for r in thesis.sources_and_evidence}

    def render(self, evidence_id: str) -> str:
        record = self._records.get(evidence_id)
        if record is None:
            return "(unknown evidence ID)"
        if isinstance(record, FilingEvidence):
            text = (
                self._texts.get(evidence_id) or record.excerpt or "(text unavailable)"
            )
            return f"{record.form} filed {record.filed_on}:\n{text}"
        if isinstance(record, CompanyFactEvidence):
            period = (
                f"{record.period_start} to {record.period_end}"
                if record.period_start
                else f"at {record.period_end}"
            )
            fact = (
                f"SEC Company Facts {record.taxonomy}:{record.concept} {period}: "
                f"{record.value:,.2f} {record.unit} (filed {record.filed_on})"
            )
            derived = self._figures(evidence_id)
            if derived:
                fact += "\nCode-computed figures that use this fact:\n" + derived
            return fact
        if isinstance(record, MarketCalendarEvidence):
            return f"Next {record.event.replace('_', ' ')}: {record.event_date}"
        return "Code-computed figures from this source:\n" + (
            self._figures(evidence_id) or "(none)"
        )

    def _figures(self, evidence_id: str) -> str:
        return "\n".join(dict.fromkeys(_figures_citing(self._thesis, evidence_id)))


def _figures_citing(value: object, evidence_id: str, path: str = "") -> Iterator[str]:
    """Every numeric field of a code-built model that cites ``evidence_id``.

    Generated guidance numbers are claims, not sources, so they are skipped.
    """
    if isinstance(value, GuidanceItem):
        return
    if isinstance(value, BaseModel):
        if evidence_id in getattr(value, "evidence_ids", []):
            numbers = {
                name: getattr(value, name)
                for name in type(value).model_fields
                if isinstance(getattr(value, name), int | float)
                and not isinstance(getattr(value, name), bool)
            }
            label = getattr(value, "metric", None) or getattr(value, "name", None)
            label = label or getattr(value, "item", None) or path
            period = getattr(value, "period", None) or getattr(
                value, "period_end", None
            )
            if numbers:
                details = ", ".join(f"{k}={v:g}" for k, v in numbers.items())
                yield f"- {label}{f' ({period})' if period else ''}: {details}"
        for name in type(value).model_fields:
            yield from _figures_citing(getattr(value, name), evidence_id, name)
    elif isinstance(value, list):
        for item in value:
            yield from _figures_citing(item, evidence_id, path)
