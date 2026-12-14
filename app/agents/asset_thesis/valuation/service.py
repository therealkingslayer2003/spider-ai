"""T2 valuation: code derives inputs and runs the DCF; the model picks scenarios.

Steps: historical base → base assumptions and history-based low/high operating
cases (code) → one schema-enforced call that picks low/base/high for the
assumptions the working hypothesis affects → DCF, model range (operating cases x
sensitivity grid), reverse DCF and own-history multiples (code) → code label.
Ineligible companies get a not-applicable valuation without a model call.
"""

import logging
from typing import Literal

from pydantic import BaseModel, Field

from app.agents.asset_thesis.evidence import PromptEvidence
from app.agents.asset_thesis.generation import GenerationPolicy, generate_section
from app.agents.asset_thesis.numeric_check import (
    allowed_percentages,
    unsupported_percentages,
)
from app.agents.asset_thesis.overview.facts import build_facts_block
from app.agents.asset_thesis.state import PreparedThesisData
from app.agents.asset_thesis.valuation.assumptions import (
    BaseAssumptions,
    derive_base_assumptions,
)
from app.agents.asset_thesis.valuation.compute import (
    ValuationOutcome,
    compute_valuation,
)
from app.agents.asset_thesis.valuation.operating_cases import (
    ScenarioPaths,
    historical_operating_range,
    scenario_paths,
)
from app.agents.asset_thesis.valuation.policy import ValuationPolicy
from app.domain.schemas.asset_thesis import (
    ScenarioChoice,
    ThesisAssetOverview,
    ThesisClaim,
    ValuationAssumptionId,
)
from app.llm.base import BaseChatModelClient
from app.llm.prompts.thesis_valuation_prompt_builder import (
    ThesisValuationPromptBuilder,
)

logger = logging.getLogger(__name__)
_STAGE = "valuation"


class _ScenarioDraftChoice(BaseModel):
    assumption: ValuationAssumptionId
    scenario: Literal["low", "base", "high"]
    rationale: ThesisClaim


class ValuationScenarioDraft(BaseModel):
    choices: list[_ScenarioDraftChoice] = Field(max_length=6)


class ThesisValuationService:
    def __init__(
        self,
        llm: BaseChatModelClient,
        prompts: ThesisValuationPromptBuilder,
        policy: ValuationPolicy,
        *,
        generation: GenerationPolicy,
    ) -> None:
        self._llm = llm
        self._prompts = prompts
        self._policy = policy
        self._generation = generation

    async def value(
        self, prepared: PreparedThesisData, overview: ThesisAssetOverview
    ) -> ValuationOutcome:
        """Ask the model for scenario choices, then calculate in code."""
        choices: list[ScenarioChoice] = []
        notes: list[str] = []
        if prepared.valuation_eligibility != "not_eligible":
            base = derive_base_assumptions(prepared.financials, self._policy)
            if base.values is not None and base.revenue_base is not None:
                history = historical_operating_range(prepared.financials, self._policy)
                paths = scenario_paths(base.values, self._policy, history)
                choices, notes = await self._choose_scenarios(
                    prepared, overview, base, paths
                )
        outcome = compute_valuation(prepared, self._policy, choices)
        outcome.notes = [*notes, *outcome.notes]
        return outcome

    async def _choose_scenarios(
        self,
        prepared: PreparedThesisData,
        overview: ThesisAssetOverview,
        base: BaseAssumptions,
        paths: ScenarioPaths,
    ) -> tuple[list[ScenarioChoice], list[str]]:
        hypothesis = overview.working_hypothesis
        selectable = [
            a
            for a in dict.fromkeys(hypothesis.affected_assumptions)
            if a in self._policy.scenario_deltas
        ]
        if not selectable or base.values is None:
            return [], []
        facts = build_facts_block(prepared.financials)
        registry = PromptEvidence()
        registry.add_company_facts(facts.facts)
        table, offered = _scenario_table(paths, selectable)
        prompt = self._prompts.build(
            company_name=prepared.entity.name if prepared.entity else "the company",
            hypothesis=hypothesis.statement.text,
            hypothesis_status=hypothesis.status,
            alternative=hypothesis.strongest_alternative_explanation.text,
            scenario_table=table,
            facts_block=facts.text,
        )
        generation = await generate_section(
            self._llm,
            prompt,
            ValuationScenarioDraft,
            registry,
            stage=_STAGE,
            policy=self._generation,
        )
        draft, _, label_notes = registry.resolve(generation.draft)
        allowed = allowed_percentages([*facts.computed_percentages, *offered], [])
        notes = [*generation.notes, *(f"{_STAGE}: {n}" for n in label_notes)]
        choices: list[ScenarioChoice] = []
        for choice in draft.choices:
            if choice.assumption not in selectable or any(
                c.assumption == choice.assumption for c in choices
            ):
                notes.append(f"{_STAGE}: ignored choice for {choice.assumption}")
                continue
            bad = unsupported_percentages(choice.rationale.text, allowed)
            if bad and choice.scenario != "base":
                notes.append(
                    f"{_STAGE}: reverted {choice.assumption} to base; rationale "
                    f"states unsupported {', '.join(f'{v:g}%' for v in bad)}"
                )
                continue
            choices.append(
                ScenarioChoice(
                    assumption=choice.assumption,
                    scenario=choice.scenario,
                    rationale=choice.rationale,
                )
            )
        return choices, notes


def _scenario_table(
    paths: ScenarioPaths, selectable: list[ValuationAssumptionId]
) -> tuple[str, list[float]]:
    lines, offered = [], []
    for assumption in selectable:
        cells = []
        for scenario in ("low", "base", "high"):
            yearly = paths[assumption][scenario]
            offered.extend(round(v * 100, 1) for v in yearly)
            cells.append(f"{scenario}: " + ", ".join(f"{v:.1%}" for v in yearly))
        lines.append(f"- {assumption}: " + " | ".join(cells))
    return "\n".join(lines), offered
