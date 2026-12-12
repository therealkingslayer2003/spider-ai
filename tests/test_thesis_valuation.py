"""T2 valuation: code-owned assumptions, DCF math, range label, multiples, service."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from app.agents.asset_thesis.generation import GenerationPolicy
from app.agents.asset_thesis.valuation import ThesisValuationService, ValuationPolicy
from app.agents.asset_thesis.valuation.assumptions import derive_base_assumptions
from app.agents.asset_thesis.valuation.dcf import (
    EquityBridge,
    implied_revenue_growth,
    run_dcf,
    sensitivity_grid,
)
from app.agents.asset_thesis.valuation.label import model_range, valuation_label
from app.agents.asset_thesis.valuation.multiples import own_history_multiples
from app.domain.schemas.asset_thesis import (
    DcfAssumptions,
    DcfForecastAssumptions,
    MarketPriceEvidence,
    ThesisAssetOverview,
)
from app.domain.schemas.thesis_data import MarketQuote, PreparedMarketData, PriceBar
from app.llm.prompts.thesis_valuation_prompt_builder import (
    ThesisValuationPromptBuilder,
)
from tests.test_thesis_data_preparation import (
    CLOSED_AS_OF,
    K26,
    _company_facts,
    _normalize,
    _row,
    _usd,
)
from tests.test_thesis_overview import _prepared

DELTAS = {
    "revenue_growth": 0.02,
    "operating_margin": 0.02,
    "tax_rate": 0.02,
    "depreciation_and_amortization_to_revenue": 0.01,
    "capital_expenditures_to_revenue": 0.01,
    "change_in_working_capital_to_revenue": 0.01,
}


def _policy(**changes: Any) -> ValuationPolicy:
    values: dict[str, Any] = {
        "version": "test-dcf-v1",
        "discount_rate": 0.09,
        "terminal_growth_rate": 0.025,
        "sensitivity_rate_step": 0.01,
        "sensitivity_growth_step": 0.005,
        "growth_floor": -0.05,
        "growth_cap": 0.25,
        "fallback_tax_rate": 0.21,
        "history_min_years": 4,
        "scenario_deltas": DELTAS,
    }
    values.update(changes)
    return ValuationPolicy(**values)


def test_policy_rejects_inconsistent_settings():
    with pytest.raises(ValueError, match="below the discount rate"):
        _policy(terminal_growth_rate=0.08)
    with pytest.raises(ValueError, match="policy-owned"):
        _policy(scenario_deltas={"discount_rate": 0.01})
    with pytest.raises(ValueError, match="floor"):
        _policy(growth_floor=0.3)


def _rich_financials():
    payload = _company_facts()
    gaap = payload["facts"]["us-gaap"]
    gaap["NetIncomeLoss"] = _usd(
        _row("2025-01-01", "2025-12-31", 30.0, K26, "2026-02-01", "10-K"),
        _row("2024-01-01", "2024-12-31", 25.0, K26, "2026-02-01", "10-K"),
        _row("2023-01-01", "2023-12-31", 24.0, K26, "2026-02-01", "10-K"),
    )
    gaap["IncomeTaxExpenseBenefit"] = _usd(
        _row("2025-01-01", "2025-12-31", 8.0, K26, "2026-02-01", "10-K")
    )
    gaap[
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
    ] = _usd(_row("2025-01-01", "2025-12-31", 40.0, K26, "2026-02-01", "10-K"))
    gaap["CashAndCashEquivalentsAtCarryingValue"] = _usd(
        _row(None, "2025-12-31", 10.0, K26, "2026-02-01", "10-K"),
        _row(None, "2026-03-31", 12.0, "q-26", "2026-05-01", "10-Q"),
    )
    return _normalize(payload=payload)


def test_base_assumptions_follow_policy_and_record_fallbacks():
    base = derive_base_assumptions(_normalize(), _policy())
    assert base.values is not None
    years = base.values.forecast_years
    assert years[0].revenue_growth == pytest.approx((120 / 100) ** 0.5 - 1)
    # Growth fades linearly toward terminal growth.
    assert years[4].revenue_growth == pytest.approx(
        years[0].revenue_growth + (0.025 - years[0].revenue_growth) * 0.8
    )
    assert years[0].operating_margin == pytest.approx(
        (30 / 100 + 30 / 111 + 40 / 120) / 3
    )
    assert years[0].tax_rate == 0.21
    assert any("policy rate 21%" in note for note in base.notes)
    assert any("no D&A add-back" in note for note in base.notes)
    assert base.revenue_base == 120

    rich = derive_base_assumptions(_rich_financials(), _policy())
    assert rich.values.forecast_years[0].tax_rate == pytest.approx(0.2)

    clamped = derive_base_assumptions(_normalize(), _policy(growth_cap=0.05))
    assert clamped.values.forecast_years[0].revenue_growth == 0.05
    assert any("clamped" in note for note in clamped.notes)


def _flat(margin: float = 0.5, growth: float = 0.0) -> DcfAssumptions:
    return DcfAssumptions(
        discount_rate=0.1,
        terminal_growth_rate=0.0,
        forecast_years=[
            DcfForecastAssumptions(
                year=year,
                revenue_growth=growth,
                operating_margin=margin,
                tax_rate=0.0,
                depreciation_and_amortization_to_revenue=0.0,
                capital_expenditures_to_revenue=0.0,
                change_in_working_capital_to_revenue=0.0,
            )
            for year in range(1, 6)
        ],
    )


BRIDGE = EquityBridge(total_debt=100.0, cash=50.0, shares=10.0)


def test_dcf_matches_a_hand_computed_perpetuity():
    outcome = run_dcf(100.0, _flat(), BRIDGE)
    # Flat 50 of FCFF forever at 10% is worth 500 of enterprise value.
    assert outcome.fcff == pytest.approx([50.0] * 5)
    assert outcome.terminal_value == pytest.approx(500.0)
    assert outcome.enterprise_value == pytest.approx(500.0)
    assert outcome.equity_value == pytest.approx(450.0)
    assert outcome.value_per_share == pytest.approx(45.0)
    assert run_dcf(100.0, _flat(), EquityBridge(None, 50.0, 10.0)).equity_value is None


def test_sensitivity_and_reverse_dcf():
    grid = sensitivity_grid(100.0, _flat(), BRIDGE, rate_step=0.01, growth_step=0.005)
    assert len(grid) == 9
    values = {(round(r, 3), round(g, 4)): v for r, g, v in grid}
    assert values[(0.1, 0.0)] == pytest.approx(45.0)
    assert values[(0.09, 0.005)] > values[(0.11, -0.005)]
    implied = implied_revenue_growth(100.0, _flat(), BRIDGE, price=45.0)
    assert implied == pytest.approx(0.0, abs=1e-6)
    higher = implied_revenue_growth(100.0, _flat(), BRIDGE, price=60.0)
    assert higher is not None and higher > 0
    assert implied_revenue_growth(100.0, _flat(), BRIDGE, price=1e9) is None


@pytest.mark.parametrize(
    ("price", "label"),
    [
        (30.0, "undervalued"),
        (45.0, "fairly_valued"),
        (70.0, "overvalued"),
        (None, "uncertain"),
    ],
)
def test_label_compares_price_with_the_model_range(price, label):
    assert valuation_label(price, model_range([40.0, None, 60.0, -5.0])) == label
    assert valuation_label(50.0, model_range([None])) == "uncertain"


def _market(price: float = 50.0, months: int = 30) -> PreparedMarketData:
    start = date(2024, 1, 31)
    bars = [
        PriceBar(day=start + timedelta(days=30 * i), close=40.0 + i, dividend=0.0)
        for i in range(months)
    ]
    evidence = MarketPriceEvidence(
        evidence_id="price:fake:EXM",
        url="https://example.test/quote",
        retrieved_at=CLOSED_AS_OF,
        provider="fake",
        price_as_of=CLOSED_AS_OF,
    )
    return PreparedMarketData(
        provider="fake",
        quote=MarketQuote(
            price=price,
            price_as_of=CLOSED_AS_OF,
            basis="daily_close",
            evidence=evidence,
        ),
        daily_history=bars,
        history_evidence=evidence.model_copy(update={"evidence_id": "history:fake"}),
    )


def test_multiples_compare_with_own_history():
    result = own_history_multiples(_rich_financials(), _market())
    by_name = {m.metric: m for m in result.multiples}
    pe = by_name["price_to_earnings"]
    # Latest shares 49, latest net income 30.
    assert pe.current.value == pytest.approx(50.0 * 49 / 30)
    assert pe.historical_median.value is not None
    assert pe.history_start is not None and pe.history_end is not None
    assert "history:fake" in pe.evidence_ids
    assert "ev_to_ebit" in by_name
    assert any("latest share count" in note for note in result.notes)

    short = own_history_multiples(_rich_financials(), _market(months=5))
    assert short.multiples[0].historical_median.value is None


class _Model:
    def __init__(self, *payloads: dict[str, Any]) -> None:
        self.payloads = list(payloads)
        self.prompts: list[str] = []

    async def generate(self, message: str, *, response_schema: Any) -> Any:
        self.prompts.append(message)
        return response_schema.model_validate(self.payloads.pop(0))


def _overview(status: str = "supported", assumptions=None) -> ThesisAssetOverview:
    return ThesisAssetOverview(
        business_description={"text": "Example runs a network.", "evidence_ids": []},
        main_economic_drivers=[],
        historical_financial_context=[],
        exposure_map=[],
        working_hypothesis={
            "statement": {"text": "Volume growth accelerates.", "evidence_ids": []},
            "affected_assumptions": assumptions or ["revenue_growth", "discount_rate"],
            "strongest_alternative_explanation": {
                "text": "Pricing drove growth.",
                "evidence_ids": [],
            },
            "status": status,
        },
    )


def _service(model: _Model) -> ThesisValuationService:
    return ThesisValuationService(
        model,  # type: ignore[arg-type]
        ThesisValuationPromptBuilder(),
        _policy(),
        generation=GenerationPolicy(infra_retries=0, infra_backoff_seconds=0),
    )


def _eligible_prepared():
    prepared = _prepared()
    return prepared.model_copy(
        update={"financials": _rich_financials(), "market_data": _market()}
    )


async def test_service_applies_chosen_scenarios_and_labels_in_code():
    model = _Model(
        {
            "choices": [
                {
                    "assumption": "revenue_growth",
                    "scenario": "high",
                    "rationale": {
                        "text": "Revenue grew 8.1% in FY2025.",
                        "evidence_ids": ["F1"],
                    },
                },
                {
                    "assumption": "tax_rate",
                    "scenario": "low",
                    "rationale": {"text": "Not offered.", "evidence_ids": []},
                },
            ]
        }
    )
    outcome = await _service(model).value(_eligible_prepared(), _overview())
    valuation = outcome.valuation
    prompt = model.prompts[0]
    assert "revenue_growth: low:" in prompt and "discount_rate:" not in prompt

    base = derive_base_assumptions(_rich_financials(), _policy()).values
    chosen = valuation.assumptions.values
    assert chosen.forecast_years[0].revenue_growth == pytest.approx(
        base.forecast_years[0].revenue_growth + 0.02
    )
    assert chosen.discount_rate == 0.09
    assert [c.assumption for c in valuation.scenario_choices] == ["revenue_growth"]
    assert (
        valuation.scenario_choices[0].rationale.evidence_ids[0].startswith("sec-fact:")
    )
    assert any("ignored choice for tax_rate" in note for note in outcome.notes)
    # Three operating cases x the 3x3 sensitivity grid; three fiscal years are
    # too few for history cases, so low/high fall back to the policy steps.
    assert len(valuation.sensitivity) == 27
    assert [c.case for c in valuation.operating_cases] == ["low", "base", "high"]
    assert [c.basis for c in valuation.operating_cases] == [
        "policy_delta",
        "selected_assumptions",
        "policy_delta",
    ]
    assert any("policy steps" in c.text for c in valuation.limitations)
    per_share = valuation.calculated_results.intrinsic_value_per_share.value
    assert per_share is not None
    assert outcome.conclusion in {"undervalued", "fairly_valued", "overvalued"}
    assert valuation.price_implied_view is not None
    assert valuation.assumptions.config_version == "test-dcf-v1"


async def test_service_reverts_unsupported_rationale_and_skips_model_when_ineligible():
    model = _Model(
        {
            "choices": [
                {
                    "assumption": "revenue_growth",
                    "scenario": "high",
                    "rationale": {
                        "text": "Growth will reach 31.7%.",
                        "evidence_ids": [],
                    },
                }
            ]
        }
    )
    outcome = await _service(model).value(_eligible_prepared(), _overview())
    assert outcome.valuation.scenario_choices == []
    assert any("reverted revenue_growth" in note for note in outcome.notes)

    idle = _Model()
    ineligible = _eligible_prepared().model_copy(
        update={
            "valuation_eligibility": "not_eligible",
            "ineligibility_reason": "Bank holding company.",
        }
    )
    result = await _service(idle).value(ineligible, _overview())
    assert idle.prompts == []
    assert result.conclusion == "not_applicable"
    assert result.valuation.applicability == "not_applicable"
    assert result.valuation.calculated_results.intrinsic_value_per_share.value is None
    assert result.valuation.historical_multiples


async def test_service_without_selectable_assumptions_makes_no_model_call():
    idle = _Model()
    outcome = await _service(idle).value(
        _eligible_prepared(), _overview(assumptions=["discount_rate"])
    )
    assert idle.prompts == []
    assert outcome.valuation.scenario_choices == []
    assert outcome.valuation.assumptions is not None
    assert datetime.now(UTC)  # keep the import list honest


async def test_parent_valuation_node_projects_service_outcome():
    from unittest.mock import AsyncMock

    from app.agents.asset_thesis.graph import AssetThesisGraph
    from app.agents.asset_thesis.valuation import ValuationOutcome

    prepared, overview = _eligible_prepared(), _overview()
    real = await _service(_Model({"choices": []})).value(prepared, overview)
    service = AsyncMock(spec=ThesisValuationService)
    service.value.return_value = ValuationOutcome(
        real.valuation, real.conclusion, ["valuation: note"]
    )
    graph = AssetThesisGraph(valuation=service)
    update = await graph.valuation(
        {"prepared_data": prepared, "asset_overview": overview}
    )
    service.value.assert_awaited_once_with(prepared, overview)
    assert update == {
        "valuation": real.valuation,
        "valuation_conclusion": real.conclusion,
        "dropped_claims": ["valuation: note"],
    }
