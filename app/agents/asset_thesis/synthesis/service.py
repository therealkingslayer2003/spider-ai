"""T5: one structured call writes the thesis overview and position summaries.

Code owns the label and the figures; the model explains them. After the call,
code checks each claim:

- a percentage the inputs do not contain, or a valuation label other than the
  code label, replaces a required claim with a code-written sentence and drops
  an optional limitation;
- every replacement is recorded in ``dropped_claims``.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel, Field

from app.agents.asset_thesis.generation import GenerationPolicy, generate_section
from app.agents.asset_thesis.numeric_check import (
    allowed_percentages,
    unsupported_percentages,
)
from app.agents.asset_thesis.position import PositionMetrics
from app.agents.asset_thesis.state import PreparedThesisData
from app.agents.asset_thesis.synthesis.inputs import render_inputs
from app.agents.asset_thesis.valuation.label import ValuationLabel
from app.domain.schemas.asset_thesis import (
    PositionReading,
    ShortThesisOverview,
    ThesisAssetOverview,
    ThesisCatalyst,
    ThesisClaim,
    ThesisCurrentPosition,
    ThesisEvidence,
    ThesisRisksAndInvalidation,
    ThesisValuation,
)
from app.llm.base import BaseChatModelClient
from app.llm.prompts.thesis_synthesis_prompt_builder import (
    LABEL_MEANINGS,
    ThesisSynthesisPromptBuilder,
)

logger = logging.getLogger(__name__)
_STAGE = "synthesis"
_LABEL_PHRASES = {
    "undervalued": ("undervalued",),
    "fairly_valued": ("fairly valued", "fairly_valued", "fairly-valued"),
    "overvalued": ("overvalued",),
}


class SynthesisDraft(BaseModel):
    investment_thesis: ThesisClaim
    valuation_rationale: ThesisClaim
    principal_limitations: list[ThesisClaim] = Field(max_length=4)
    business_health_summary: ThesisClaim
    valuation_summary: ThesisClaim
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
        prompts: ThesisSynthesisPromptBuilder,
        *,
        policy: GenerationPolicy,
    ) -> None:
        self._llm = llm
        self._prompts = prompts
        self._policy = policy

    async def synthesize(
        self,
        *,
        asset: str,
        as_of: datetime,
        prepared: PreparedThesisData,
        overview: ThesisAssetOverview,
        valuation: ThesisValuation,
        valuation_conclusion: ValuationLabel,
        metrics: PositionMetrics,
        catalysts: list[ThesisCatalyst],
        risks: ThesisRisksAndInvalidation,
        evidence: list[ThesisEvidence],
    ) -> SynthesisOutcome:
        inputs = render_inputs(
            prepared=prepared,
            overview=overview,
            valuation=valuation,
            metrics=metrics,
            catalysts=catalysts,
            risks=risks,
            evidence=evidence,
        )
        prompt = self._prompts.build(
            company_name=prepared.entity.name if prepared.entity else asset,
            asset=asset,
            as_of=str(as_of.date()),
            valuation_label=valuation_conclusion,
            inputs_block=inputs.text,
        )
        generation = await generate_section(
            self._llm,
            prompt,
            SynthesisDraft,
            inputs.registry,
            stage=_STAGE,
            policy=self._policy,
        )
        draft, _, label_notes = inputs.registry.resolve(generation.draft)
        notes = [*generation.notes, *(f"{_STAGE}: {n}" for n in label_notes)]
        check = _ClaimCheck(
            allowed=allowed_percentages(metrics.ratio_percentages(), [inputs.text]),
            label=valuation_conclusion,
            notes=notes,
        )
        fallback_summary = ThesisClaim(
            text=(
                "The computed figures are listed below; the generated summary was "
                "removed because it failed a code check."
            ),
            evidence_ids=[],
        )
        overview_out = ShortThesisOverview(
            investment_thesis=check.claim(
                "investment_thesis",
                draft.investment_thesis,
                overview.working_hypothesis.statement,
            ),
            valuation_conclusion=valuation_conclusion,
            valuation_rationale=check.claim(
                "valuation_rationale",
                draft.valuation_rationale,
                valuation_rationale_fallback(valuation, valuation_conclusion),
            ),
            principal_limitations=[
                claim
                for claim in draft.principal_limitations
                if check.keep("principal_limitations", claim)
            ],
        )
        readings = metrics.readings()
        summaries = {
            "business_health": draft.business_health_summary,
            "valuation": draft.valuation_summary,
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
            "thesis.synthesis.done asset=%s label=%s notes=%d",
            asset,
            valuation_conclusion,
            len(notes),
        )
        return SynthesisOutcome(overview_out, position, notes)


@dataclass
class _ClaimCheck:
    allowed: set[float]
    label: str
    notes: list[str]

    def problem(self, claim: ThesisClaim) -> str | None:
        bad = unsupported_percentages(claim.text, self.allowed)
        if bad:
            return "states unsupported " + ", ".join(f"{v:g}%" for v in bad)
        text = claim.text.casefold()
        for other, phrases in _LABEL_PHRASES.items():
            if other != self.label and any(p in text for p in phrases):
                return f"calls the stock {other}, but the code label is {self.label}"
        return None

    def claim(
        self, field: str, claim: ThesisClaim, fallback: ThesisClaim
    ) -> ThesisClaim:
        problem = self.problem(claim)
        if problem is None:
            return claim
        self.notes.append(f"{_STAGE}: replaced {field}; it {problem}")
        return fallback

    def keep(self, field: str, claim: ThesisClaim) -> bool:
        problem = self.problem(claim)
        if problem is not None:
            self.notes.append(f"{_STAGE}: dropped a {field} item; it {problem}")
        return problem is None


def valuation_rationale_fallback(
    valuation: ThesisValuation, label: ValuationLabel
) -> ThesisClaim:
    """A code-written rationale used when the generated one fails a check."""
    price = valuation.reference_price
    if label == "not_applicable":
        return ThesisClaim(
            text=(
                f"The valuation model does not apply: {valuation.not_applicable_reason}"
            ),
            evidence_ids=[],
        )
    values = [
        p.intrinsic_value_per_share.value
        for p in valuation.sensitivity
        if p.intrinsic_value_per_share.value is not None
        and p.intrinsic_value_per_share.value > 0
    ]
    if label == "uncertain" or price.value is None or not values:
        reason = (
            price.unavailable_reason
            or valuation.assumptions_unavailable_reason
            or "the model produced no range"
        )
        return ThesisClaim(
            text=(
                "The price could not be compared with a model range under the "
                f"stated assumptions: {reason}"
            ),
            evidence_ids=list(price.evidence_ids),
        )
    return ThesisClaim(
        text=(
            f"Under the stated assumptions, {LABEL_MEANINGS[label]}: the "
            f"reference price is ${price.value:,.2f} and the model range is "
            f"${min(values):,.2f} to ${max(values):,.2f} per share."
        ),
        evidence_ids=list(price.evidence_ids),
    )
