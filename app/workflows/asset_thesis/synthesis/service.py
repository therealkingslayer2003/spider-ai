"""T5: one structured call writes the stances, the thesis overview, and the
position summaries. Code writes the limitations.

Code owns the consensus and the figures; the model judges the evidence against
them and explains. After the call, code checks each claim:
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

from pydantic import BaseModel, create_model

from app.domain.schemas.asset_thesis import (
    PositionReading,
    ShortThesisOverview,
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
from app.workflows.asset_thesis.consensus.stances import (
    StanceDraft,
    StancePolicy,
    finalize_stances,
)
from app.workflows.asset_thesis.generation import generate_section
from app.workflows.asset_thesis.overview.facts import quarter_amounts
from app.workflows.asset_thesis.prompts.synthesis import (
    ThesisSynthesisPromptBuilder,
)
from app.workflows.asset_thesis.state import PositionMetrics, PreparedThesisData
from app.workflows.asset_thesis.synthesis.inputs import render_inputs
from app.workflows.asset_thesis.synthesis.limitations import build_limitations

logger = logging.getLogger(__name__)
_STAGE = "synthesis"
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
    """``synthesis_schema`` puts ``stances`` first, one required field per figure."""

    investment_thesis: InvestmentThesisDraft
    business_health_summary: ThesisClaim
    expectations_summary: ThesisClaim
    recent_changes_summary: ThesisClaim
    price_context_summary: ThesisClaim


def synthesis_schema(items: list[StanceItemId]) -> type[BaseModel]:
    """A draft that cannot skip a figure: a list let a small model stop at one."""
    stances = create_model(
        "StancesDraft", **{item: (StanceDraft, ...) for item in items}
    )
    # Generated in this order, so the thesis is written after the stances.
    return create_model(
        "SynthesisWithStancesDraft",
        stances=(stances, ...),
        **{
            name: (field.annotation, ...)
            for name, field in SynthesisDraft.model_fields.items()
        },
    )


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
        comparisons = compare_items(
            prepared,
            market.consensus,
            market.guidance,
            guidance_tolerance=self._stance_policy.guidance_tolerance,
        )
        inputs = render_inputs(
            comparisons=comparisons,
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
            synthesis_schema([figure.item for figure in market.consensus]),
            inputs.registry,
            stage=_STAGE,
            policy=self._policy,
        )
        draft, _, label_notes = inputs.registry.resolve(generation.draft)
        notes = [*generation.notes, *(f"{_STAGE}: {n}" for n in label_notes)]
        check = _ClaimCheck(
            allowed=allowed_percentages(
                [
                    *metrics.ratio_percentages(),
                    *(
                        rate
                        for comparison in comparisons.values()
                        for rate in comparison_percentages(comparison)
                    ),
                ],
                [inputs.text],
            ),
            inputs=inputs.text,
            quarter_amounts=quarter_amounts(prepared.financials),
            notes=notes,
        )
        market_data = prepared.market_data
        stances, stance_notes = finalize_stances(
            {
                item: getattr(draft.stances, item)
                for item in type(draft.stances).model_fields
            },
            market.consensus,
            comparisons,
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
            ",".join(f"{s.item}:{s.stance}" for s in stances),
            len(notes),
        )
        return SynthesisOutcome(overview_out, position, notes)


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
