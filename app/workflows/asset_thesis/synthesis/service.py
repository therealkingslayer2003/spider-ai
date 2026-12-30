"""T5: one call per consensus figure takes a stance; a last call writes the summary.

Code owns the consensus, the figures and the computed signals; the model argues both
sides of each figure, weighs them, and commits. Revenue comes first, because the view
on it feeds EPS for the same year. The last call explains the stances, and code
writes the limitations. After each call, code checks the claims:
- a percentage the inputs do not contain, or a valuation word, replaces a
  required claim with a code-written sentence and drops an optional one;
- each stance passes the stance checks (``consensus.stances``);
- a sentence of the investment thesis without a source is dropped;
- every replacement and downgrade is recorded in ``dropped_claims``.
"""

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel

from app.domain.schemas.asset_thesis import (
    ExpectationStance,
    PositionReading,
    ShortThesisOverview,
    StanceComparison,
    StanceItemId,
    ThesisAssetOverview,
    ThesisCatalyst,
    ThesisClaim,
    ThesisCurrentPosition,
    ThesisEvidence,
    ThesisMarketExpectations,
    ThesisRisksAndInvalidation,
)
from app.grounding.generation import GenerationPolicy
from app.grounding.numeric_check import (
    allowed_percentages,
    quarters_called_years,
    reversed_moves,
    unsupported_dollars,
    unsupported_percentages,
)
from app.llm.base import BaseChatModelClient
from app.workflows.asset_thesis.consensus.comparison import (
    compare_items,
    comparison_percentages,
)
from app.workflows.asset_thesis.consensus.signals import SignalPolicy, build_signals
from app.workflows.asset_thesis.consensus.stances import (
    StanceDraft,
    StancePolicy,
    finalize_stance,
)
from app.workflows.asset_thesis.generation import generate_section
from app.workflows.asset_thesis.overview.facts import quarter_amounts
from app.workflows.asset_thesis.prompts.stance import ThesisStancePromptBuilder
from app.workflows.asset_thesis.prompts.synthesis import ThesisSynthesisPromptBuilder
from app.workflows.asset_thesis.state import PositionMetrics, PreparedThesisData
from app.workflows.asset_thesis.synthesis.inputs import (
    Findings,
    render_inputs,
    render_stance_inputs,
)
from app.workflows.asset_thesis.synthesis.limitations import build_limitations

logger = logging.getLogger(__name__)
_STAGE = "synthesis"
_STANCE_STAGE = "stance"
_PLACEHOLDER = re.compile(r"\[[a-z][a-z ]*\]|<[a-z][a-z ]*>", re.IGNORECASE)
_VALUATION_WORDS = (
    "undervalued",
    "overvalued",
    "fairly valued",
    "fairly_valued",
    "fairly-valued",
)


class InvestmentThesisDraft(BaseModel):
    """One sentence per field, each with its own sources."""

    what_it_does: ThesisClaim
    what_the_price_reflects: ThesisClaim
    the_case: ThesisClaim
    what_to_watch: ThesisClaim


class SynthesisDraft(BaseModel):
    investment_thesis: InvestmentThesisDraft
    business_health_summary: ThesisClaim
    expectations_summary: ThesisClaim
    recent_changes_summary: ThesisClaim
    price_context_summary: ThesisClaim


@dataclass
class SynthesisOutcome:
    short_thesis_overview: ShortThesisOverview
    current_position: ThesisCurrentPosition
    notes: list[str] = field(default_factory=list)


class ThesisSynthesisService:
    def __init__(
        self,
        llm: BaseChatModelClient,
        stance_prompts: ThesisStancePromptBuilder,
        prompts: ThesisSynthesisPromptBuilder,
        *,
        policy: GenerationPolicy,
        stance_policy: StancePolicy,
        signal_policy: SignalPolicy,
    ) -> None:
        self._llm = llm
        self._stance_prompts = stance_prompts
        self._prompts = prompts
        self._policy = policy
        self._stance_policy = stance_policy
        self._signal_policy = signal_policy

    async def synthesize(
        self,
        *,
        asset: str,
        as_of: datetime,
        prepared: PreparedThesisData,
        overview: ThesisAssetOverview,
        market: ThesisMarketExpectations,
        metrics: PositionMetrics,
        catalysts: list[ThesisCatalyst],
        risks: ThesisRisksAndInvalidation,
        evidence: list[ThesisEvidence],
    ) -> SynthesisOutcome:
        findings = Findings(overview, market, metrics, catalysts, risks, evidence)
        comparisons = compare_items(
            prepared,
            market.consensus,
            market.guidance,
            guidance_tolerance=self._stance_policy.guidance_tolerance,
        )
        company = {
            "company_name": prepared.entity.name if prepared.entity else asset,
            "asset": asset,
            "as_of": str(as_of.date()),
        }
        notes: list[str] = []
        stances = await self._take_stances(
            findings, prepared, comparisons, company, notes
        )
        inputs = render_inputs(findings, stances)
        generation = await generate_section(
            self._llm,
            self._prompts.build(**company, inputs_block=inputs.text),
            SynthesisDraft,
            inputs.registry,
            stage=_STAGE,
            policy=self._policy,
        )
        draft, _, label_notes = inputs.registry.resolve(generation.draft)
        notes += [*generation.notes, *(f"{_STAGE}: {n}" for n in label_notes)]
        check = _claim_check(findings, prepared, comparisons, inputs.text, notes)
        fallback_summary = ThesisClaim(
            text=(
                "The computed figures are listed below; the generated summary was "
                "removed because it failed a code check."
            ),
            evidence_ids=[],
        )
        points = [
            claim
            for name in type(draft.investment_thesis).model_fields
            if check.keep(
                f"investment_thesis.{name}",
                claim := getattr(draft.investment_thesis, name),
                sourced=True,
            )
        ] or [overview.working_hypothesis.statement]
        overview_out = ShortThesisOverview(
            investment_thesis=ThesisClaim(
                text=" ".join(point.text for point in points),
                evidence_ids=list(
                    dict.fromkeys(e for point in points for e in point.evidence_ids)
                ),
            ),
            investment_thesis_points=points,
            stances=stances,
            principal_limitations=build_limitations(
                prepared,
                market,
                comparisons,
                catalysts,
                risks,
                min_analysts=self._stance_policy.min_analysts,
            ),
        )
        readings = metrics.readings()
        summaries = {
            "business_health": draft.business_health_summary,
            "expectations": draft.expectations_summary,
            "recent_changes": draft.recent_changes_summary,
            "price_context": draft.price_context_summary,
        }
        position = ThesisCurrentPosition(
            **{
                name: PositionReading(
                    summary=check.claim(
                        f"{name}_summary", summaries[name], fallback_summary
                    ),
                    metrics=readings[name],
                )
                for name in readings
            }
        )
        logger.info(
            "thesis.synthesis.done asset=%s stances=%s notes=%d",
            asset,
            ",".join(f"{s.item}:{s.stance}/{s.confidence}" for s in stances),
            len(notes),
        )
        return SynthesisOutcome(overview_out, position, notes)

    async def _take_stances(
        self,
        findings: Findings,
        prepared: PreparedThesisData,
        comparisons: dict[StanceItemId, StanceComparison],
        company: dict[str, str],
        notes: list[str],
    ) -> list[ExpectationStance]:
        """One call per figure, in consensus order: revenue before EPS."""
        market = findings.market
        signals = build_signals(
            prepared, market.consensus, comparisons, self._signal_policy
        )
        sourced_ids = {
            record.evidence_id
            for record in findings.evidence
            if record.kind in ("filing", "company_fact")
        }
        market_data = prepared.market_data
        next_earnings = market_data.next_earnings if market_data is not None else None
        taken: dict[str, ExpectationStance] = {}
        for figure in market.consensus:
            metric, _, period = figure.item.partition("_")
            comparison, computed = comparisons[figure.item], signals[figure.item]
            inputs = render_stance_inputs(
                findings,
                figure,
                comparison,
                computed,
                taken.get(f"revenue_{period}") if metric == "eps" else None,
            )
            draft: StanceDraft | None = None
            if figure.analysts >= self._stance_policy.min_analysts:
                generation = await generate_section(
                    self._llm,
                    self._stance_prompts.build(
                        **company, metric=metric, inputs=inputs.text
                    ),
                    StanceDraft,
                    inputs.registry,
                    stage=_STANCE_STAGE,
                    policy=self._policy,
                )
                draft, _, label_notes = inputs.registry.resolve(generation.draft)
                notes += [
                    *generation.notes,
                    *(f"{_STANCE_STAGE}: {n}" for n in label_notes),
                ]
            taken[figure.item], stance_notes = finalize_stance(
                draft,
                figure,
                comparison,
                computed,
                market.freshness,
                policy=self._stance_policy,
                sourced_ids=sourced_ids,
                next_earnings=next_earnings.event_date if next_earnings else None,
                problem=_claim_check(
                    findings, prepared, comparisons, inputs.text, notes
                ).problem,
            )
            notes += [f"{_STAGE}: {n}" for n in stance_notes]
        return list(taken.values())


def _claim_check(
    findings: Findings,
    prepared: PreparedThesisData,
    comparisons: dict[StanceItemId, StanceComparison],
    inputs: str,
    notes: list[str],
) -> "_ClaimCheck":
    rates = [
        rate
        for comparison in comparisons.values()
        for rate in comparison_percentages(comparison)
    ]
    return _ClaimCheck(
        allowed=allowed_percentages(
            [*findings.metrics.ratio_percentages(), *rates], [inputs]
        ),
        inputs=inputs,
        quarter_amounts=quarter_amounts(prepared.financials),
        notes=notes,
    )


@dataclass
class _ClaimCheck:
    allowed: set[float]
    inputs: str
    quarter_amounts: list[float]
    notes: list[str]

    def problem(self, claim: ThesisClaim) -> str | None:
        bad = unsupported_percentages(claim.text, self.allowed)
        if bad:
            return "states unsupported " + ", ".join(f"{v:g}%" for v in bad)
        if dollars := unsupported_dollars(claim.text, self.inputs):
            return "states unsupported " + ", ".join(dollars)
        text = claim.text.casefold()
        mislabelled = quarters_called_years(claim.text, self.quarter_amounts)
        if mislabelled:
            return f"calls a quarter's {mislabelled[0]} a fiscal year's"
        if moves := reversed_moves(claim.text):
            return f"states a move the wrong way round ({moves[0]})"
        if _PLACEHOLDER.search(claim.text):
            return "contains a placeholder instead of a fact"
        word = next((w for w in _VALUATION_WORDS if w in text), None)
        if word:
            return f"uses the valuation word '{word}'"
        return None

    def claim(
        self, field: str, claim: ThesisClaim, fallback: ThesisClaim
    ) -> ThesisClaim:
        problem = self.problem(claim)
        if problem is None:
            return claim
        self.notes.append(f"{_STAGE}: replaced {field}; it {problem}")
        return fallback

    def keep(self, field: str, claim: ThesisClaim, *, sourced: bool = False) -> bool:
        problem = self.problem(claim)
        if problem is None and sourced and not claim.evidence_ids:
            problem = "cites no source"
        if problem is not None:
            self.notes.append(f"{_STAGE}: dropped a {field} item; it {problem}")
        return problem is None
