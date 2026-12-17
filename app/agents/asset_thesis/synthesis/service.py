"""T5: one structured call writes the stances, the thesis overview, and the
position summaries.

Code owns the consensus and the figures; the model judges the evidence against
them and explains. After the call, code checks each claim:
- a percentage the inputs do not contain, or a valuation word, replaces a
  required claim with a code-written sentence and drops an optional one;
- each stance passes the stance checks (``consensus.stances``);
- every replacement and downgrade is recorded in ``dropped_claims``.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel, Field

from app.agents.asset_thesis.consensus.stances import (
    StanceDraft,
    StancePolicy,
    finalize_stances,
)
from app.agents.asset_thesis.generation import GenerationPolicy, generate_section
from app.agents.asset_thesis.numeric_check import (
    allowed_percentages,
    unsupported_percentages,
)
from app.agents.asset_thesis.state import PositionMetrics, PreparedThesisData
from app.agents.asset_thesis.synthesis.inputs import render_inputs
from app.domain.schemas.asset_thesis import (
    PositionReading,
    ShortThesisOverview,
    ThesisAssetOverview,
    ThesisCatalyst,
    ThesisClaim,
    ThesisCurrentPosition,
    ThesisEvidence,
    ThesisMarketExpectations,
    ThesisRisksAndInvalidation,
)
from app.llm.base import BaseChatModelClient
from app.llm.prompts.thesis_synthesis_prompt_builder import (
    ThesisSynthesisPromptBuilder,
)

logger = logging.getLogger(__name__)
_STAGE = "synthesis"
_VALUATION_WORDS = (
    "undervalued",
    "overvalued",
    "fairly valued",
    "fairly_valued",
    "fairly-valued",
)


class SynthesisDraft(BaseModel):
    stances: list[StanceDraft] = Field(max_length=4)
    investment_thesis: ThesisClaim
    principal_limitations: list[ThesisClaim] = Field(max_length=4)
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
        prompts: ThesisSynthesisPromptBuilder,
        *,
        policy: GenerationPolicy,
        stance_policy: StancePolicy,
    ) -> None:
        self._llm = llm
        self._prompts = prompts
        self._policy = policy
        self._stance_policy = stance_policy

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
        inputs = render_inputs(
            prepared=prepared,
            overview=overview,
            market=market,
            metrics=metrics,
            catalysts=catalysts,
            risks=risks,
            evidence=evidence,
        )
        prompt = self._prompts.build(
            company_name=prepared.entity.name if prepared.entity else asset,
            asset=asset,
            as_of=str(as_of.date()),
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
            notes=notes,
        )
        market_data = prepared.market_data
        stances, stance_notes = finalize_stances(
            draft.stances,
            market.consensus,
            market.guidance,
            market.freshness,
            policy=self._stance_policy,
            sourced_ids={
                record.evidence_id
                for record in evidence
                if record.kind in ("filing", "company_fact")
            },
            next_earnings=(
                market_data.next_earnings.event_date
                if market_data is not None and market_data.next_earnings is not None
                else None
            ),
            problem=check.problem,
        )
        notes.extend(f"{_STAGE}: {n}" for n in stance_notes)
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
            stances=stances,
            principal_limitations=[
                claim
                for claim in draft.principal_limitations
                if check.keep("principal_limitations", claim)
            ],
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
            ",".join(f"{s.item}:{s.stance}" for s in stances),
            len(notes),
        )
        return SynthesisOutcome(overview_out, position, notes)


@dataclass
class _ClaimCheck:
    allowed: set[float]
    notes: list[str]

    def problem(self, claim: ThesisClaim) -> str | None:
        bad = unsupported_percentages(claim.text, self.allowed)
        if bad:
            return "states unsupported " + ", ".join(f"{v:g}%" for v in bad)
        text = claim.text.casefold()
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

    def keep(self, field: str, claim: ThesisClaim) -> bool:
        problem = self.problem(claim)
        if problem is not None:
            self.notes.append(f"{_STAGE}: dropped a {field} item; it {problem}")
        return problem is None
