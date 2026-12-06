"""T2 valuation: code derives inputs and runs the DCF; the model picks scenarios.

Steps: historical base → base assumptions (code) → one schema-enforced call that
picks low/base/high for the assumptions the working hypothesis affects → DCF,
sensitivity range, reverse DCF and own-history multiples (code) → code label.
Ineligible companies get a not-applicable valuation without a model call.
"""

import logging
from dataclasses import dataclass, field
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
from app.agents.asset_thesis.valuation.dcf import (
    EquityBridge,
    implied_revenue_growth,
    run_dcf,
    sensitivity_grid,
)
from app.agents.asset_thesis.valuation.label import (
    ValuationLabel,
    model_range,
    valuation_label,
)
from app.agents.asset_thesis.valuation.multiples import own_history_multiples
from app.agents.asset_thesis.valuation.policy import ValuationPolicy
from app.domain.schemas.asset_thesis import (
    DcfAssumptionBasis,
    DcfAssumptions,
    DcfResults,
    DcfSensitivityPoint,
    FinancialValue,
    PriceImpliedView,
    ScenarioChoice,
    ThesisAssetOverview,
    ThesisClaim,
    ThesisFinancialInput,
    ThesisReferencePrice,
    ThesisValuation,
    ValuationAssumptionId,
)
from app.llm.base import BaseChatModelClient
from app.llm.prompts.thesis_valuation_prompt_builder import (
    ThesisValuationPromptBuilder,
)

logger = logging.getLogger(__name__)
_STAGE = "valuation"
_FIELD = {
    "revenue_growth": "revenue_growth",
    "operating_margin": "operating_margin",
    "tax_rate": "tax_rate",
    "depreciation_and_amortization_to_revenue": (
        "depreciation_and_amortization_to_revenue"
    ),
    "capital_expenditures_to_revenue": "capital_expenditures_to_revenue",
    "change_in_working_capital_to_revenue": "change_in_working_capital_to_revenue",
}
_NON_NEGATIVE = {
    "tax_rate",
    "depreciation_and_amortization_to_revenue",
    "capital_expenditures_to_revenue",
}
_BASE_METRICS = {
    "revenue",
    "operating_income",
    "income_tax_expense",
    "income_before_tax",
    "depreciation_and_amortization",
    "capital_expenditures",
}
_BRIDGE_METRICS = {
    "current_assets",
    "current_liabilities",
    "cash_and_cash_equivalents",
    "total_debt",
    "shares_outstanding",
}


class _ScenarioDraftChoice(BaseModel):
    assumption: ValuationAssumptionId
    scenario: Literal["low", "base", "high"]
    rationale: ThesisClaim


class ValuationScenarioDraft(BaseModel):
    choices: list[_ScenarioDraftChoice] = Field(max_length=6)


@dataclass
class ValuationOutcome:
    valuation: ThesisValuation
    conclusion: ValuationLabel
    notes: list[str] = field(default_factory=list)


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
        financials, market = prepared.financials, prepared.market_data
        quote = market.quote if market else None
        price = quote.price if quote else None
        reference = (
            ThesisReferencePrice(
                value=quote.price,
                as_of=quote.price_as_of,
                evidence_ids=[quote.evidence.evidence_id],
            )
            if quote
            else ThesisReferencePrice(
                value=None,
                unavailable_reason="No market price is available for as_of.",
                as_of=None,
                evidence_ids=[],
            )
        )
        historical_base = _historical_base(prepared)
        multiples = own_history_multiples(financials, market)
        bridge = _bridge(prepared)

        if prepared.valuation_eligibility == "not_eligible":
            reason = prepared.ineligibility_reason or "Outside the v1 model scope."
            return ValuationOutcome(
                valuation=ThesisValuation(
                    applicability="not_applicable",
                    not_applicable_reason=reason,
                    historical_base=historical_base,
                    assumptions=None,
                    assumptions_unavailable_reason=reason,
                    reference_price=reference,
                    calculated_results=_empty_results(reason),
                    sensitivity=[],
                    price_implied_view=None,
                    price_implied_unavailable_reason=reason,
                    historical_multiples=multiples.multiples,
                    limitations=_claims(multiples.notes),
                ),
                conclusion="not_applicable",
            )

        base = derive_base_assumptions(financials, self._policy)
        if base.values is None or base.revenue_base is None:
            reason = base.unavailable_reason or "Base assumptions are unavailable."
            return ValuationOutcome(
                valuation=ThesisValuation(
                    applicability="applicable",
                    historical_base=historical_base,
                    assumptions=None,
                    assumptions_unavailable_reason=reason,
                    reference_price=reference,
                    calculated_results=_empty_results(reason),
                    sensitivity=[],
                    price_implied_view=None,
                    price_implied_unavailable_reason=reason,
                    historical_multiples=multiples.multiples,
                    limitations=_claims([*base.notes, *multiples.notes]),
                ),
                conclusion="uncertain",
            )

        choices, notes = await self._choose_scenarios(prepared, overview, base)
        assumptions = _apply(base.values, choices, self._policy)
        outcome = run_dcf(base.revenue_base, assumptions, bridge)
        grid = sensitivity_grid(
            base.revenue_base,
            assumptions,
            bridge,
            rate_step=self._policy.sensitivity_rate_step,
            growth_step=self._policy.sensitivity_growth_step,
        )
        value_range = model_range([value for _, _, value in grid])
        conclusion = valuation_label(price, value_range)
        implied = (
            implied_revenue_growth(base.revenue_base, assumptions, bridge, price)
            if price is not None
            else None
        )
        price_view, price_reason = _price_implied(implied, base, quote, price)
        bridge_reason = "Total debt, cash, or shares outstanding are unavailable."
        valuation = ThesisValuation(
            applicability="applicable",
            historical_base=historical_base,
            assumptions=DcfAssumptionBasis(
                config_version=self._policy.version, values=assumptions
            ),
            scenario_choices=choices,
            reference_price=reference,
            calculated_results=DcfResults(
                forecast_fcff=[FinancialValue(value=v) for v in outcome.fcff],
                terminal_value=FinancialValue(value=outcome.terminal_value),
                enterprise_value=FinancialValue(value=outcome.enterprise_value),
                equity_value=_value(outcome.equity_value, bridge_reason),
                intrinsic_value_per_share=_value(
                    outcome.value_per_share, bridge_reason
                ),
                upside_downside=_value(
                    outcome.value_per_share / price - 1
                    if outcome.value_per_share is not None and price
                    else None,
                    "A per-share value and a price are both needed.",
                ),
            ),
            sensitivity=[
                DcfSensitivityPoint(
                    discount_rate=rate,
                    terminal_growth_rate=growth,
                    intrinsic_value_per_share=_value(value, bridge_reason),
                )
                for rate, growth, value in grid
            ],
            price_implied_view=price_view,
            price_implied_unavailable_reason=price_reason,
            historical_multiples=multiples.multiples,
            limitations=_claims([*base.notes, *multiples.notes]),
        )
        logger.info(
            "thesis.valuation.done label=%s per_share=%s range=%s implied_growth=%s",
            conclusion,
            outcome.value_per_share,
            value_range,
            implied,
        )
        return ValuationOutcome(valuation, conclusion, notes)

    async def _choose_scenarios(
        self,
        prepared: PreparedThesisData,
        overview: ThesisAssetOverview,
        base: BaseAssumptions,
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
        table, offered = self._scenario_table(base.values, selectable)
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
        self, values: DcfAssumptions, selectable: list[str]
    ) -> tuple[str, list[float]]:
        lines, offered = [], []
        for assumption in selectable:
            delta = self._policy.scenario_deltas[assumption]
            yearly = [getattr(y, _FIELD[assumption]) for y in values.forecast_years]
            cells = []
            for scenario, sign in (("low", -1), ("base", 0), ("high", 1)):
                shifted = [v + sign * delta for v in yearly]
                offered.extend(round(v * 100, 1) for v in shifted)
                cells.append(f"{scenario}: " + ", ".join(f"{v:.1%}" for v in shifted))
            lines.append(f"- {assumption}: " + " | ".join(cells))
        return "\n".join(lines), offered


def _apply(
    values: DcfAssumptions, choices: list[ScenarioChoice], policy: ValuationPolicy
) -> DcfAssumptions:
    years = []
    for year in values.forecast_years:
        update = {}
        for choice in choices:
            sign = {"low": -1, "base": 0, "high": 1}[choice.scenario]
            name = _FIELD[choice.assumption]
            shifted = (
                getattr(year, name) + sign * policy.scenario_deltas[choice.assumption]
            )
            if choice.assumption in _NON_NEGATIVE:
                shifted = max(shifted, 0.0)
            update[name] = shifted
        years.append(year.model_copy(update=update))
    return values.model_copy(update={"forecast_years": years})


def _historical_base(prepared: PreparedThesisData) -> list[ThesisFinancialInput]:
    financials = prepared.financials
    if financials is None:
        return []
    annual = [i for i in financials.annual if i.metric in _BASE_METRICS]
    # The latest *reported* value per bridge item: a 10-Q may omit an item the
    # 10-K reported, and a newer null must not hide the older value.
    latest: dict[str, ThesisFinancialInput] = {}
    for item in financials.balance_sheet:
        if item.metric not in _BRIDGE_METRICS:
            continue
        current = latest.get(item.metric)
        newer = current is None or item.period_end > current.period_end
        if current is None or (
            item.value is not None and (newer or current.value is None)
        ):
            latest[item.metric] = item
    return [*annual, *latest.values()]


def _bridge(prepared: PreparedThesisData) -> EquityBridge:
    latest = {
        item.metric: item
        for item in sorted(
            (i for i in _historical_base(prepared) if i.metric in _BRIDGE_METRICS),
            key=lambda i: i.period_end,
        )
    }

    def value(metric: str) -> float | None:
        item = latest.get(metric)
        return item.value if item else None

    return EquityBridge(
        total_debt=value("total_debt"),
        cash=value("cash_and_cash_equivalents"),
        shares=value("shares_outstanding"),
    )


def _price_implied(implied, base: BaseAssumptions, quote, price):
    if price is None or quote is None:
        return None, "No market price is available for as_of."
    if implied is None:
        return None, "No growth rate in the solver range reproduces the price."
    historical = (
        FinancialValue(value=base.historical_growth)
        if base.historical_growth is not None
        else FinancialValue(
            value=None, unavailable_reason="Revenue history is incomplete."
        )
    )
    return (
        PriceImpliedView(
            implied_annual_revenue_growth=implied,
            forecast_years=5,
            held_constant=[
                "operating_margin",
                "tax_rate",
                "depreciation_and_amortization_to_revenue",
                "capital_expenditures_to_revenue",
                "change_in_working_capital_to_revenue",
                "discount_rate",
                "terminal_growth_rate",
            ],
            historical_revenue_growth=historical,
            evidence_ids=[quote.evidence.evidence_id, *base.evidence_ids],
        ),
        None,
    )


def _value(value: float | None, reason: str) -> FinancialValue:
    if value is None:
        return FinancialValue(value=None, unavailable_reason=reason)
    return FinancialValue(value=value)


def _empty_results(reason: str) -> DcfResults:
    missing = FinancialValue(value=None, unavailable_reason=reason)
    return DcfResults(
        forecast_fcff=[missing] * 5,
        terminal_value=missing,
        enterprise_value=missing,
        equity_value=missing,
        intrinsic_value_per_share=missing,
        upside_downside=missing,
    )


def _claims(notes: list[str]) -> list[ThesisClaim]:
    return [ThesisClaim(text=note, evidence_ids=[]) for note in notes]
