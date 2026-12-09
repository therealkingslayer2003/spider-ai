"""T3 catalysts and T4 risks: baseline, exposure checks, evidence request."""

from datetime import date, timedelta
from typing import Any

from app.agents.asset_thesis.analysis import ExposureDraft, finalize_exposure
from app.agents.asset_thesis.baseline import build_baseline_block
from app.agents.asset_thesis.catalysts import ThesisCatalystsGraph
from app.agents.asset_thesis.catalysts.graph import _earnings_catalyst
from app.agents.asset_thesis.consistency import check_consistency
from app.agents.asset_thesis.evidence import filing_evidence_id
from app.agents.asset_thesis.risks import ThesisRisksGraph
from app.agents.asset_thesis.section_retrieval import SectionRetriever
from app.domain.schemas.asset_thesis import (
    BusinessLineExposure,
    MarketCalendarEvidence,
    ThesisAssetOverview,
    ThesisRisksAndInvalidation,
    ThesisValuation,
)
from app.domain.schemas.thesis_data import PreparedMarketData
from app.domain.schemas.thesis_rag import FilingEvidenceBundle, FilingRetrievalRequest
from app.llm.prompts.thesis_catalysts_prompt_builder import (
    ThesisCatalystsPromptBuilder,
)
from app.llm.prompts.thesis_risks_prompt_builder import ThesisRisksPromptBuilder
from tests.test_thesis_data_preparation import CLOSED_AS_OF
from tests.test_thesis_overview import (
    POLICY,
    _bundle,
    _excerpt,
    _Metadata,
    _Model,
    _prepared,
    _Retrieval,
)
from tests.test_thesis_plumbing import _packer

FY25 = date(2025, 12, 31)
MISSING = {"value": None, "unavailable_reason": "Not calculated in this fixture."}


def _overview() -> ThesisAssetOverview:
    return ThesisAssetOverview(
        business_description={"text": "Example runs a network.", "evidence_ids": []},
        main_economic_drivers=[],
        historical_financial_context=[],
        exposure_map=[
            BusinessLineExposure(
                business_line="Payment network",
                revenue_share=0.75,
                period_end=FY25,
                evidence_ids=["sec-chunk:line-table"],
            ),
            BusinessLineExposure(
                business_line="Services",
                revenue_share=None,
                share_unavailable_reason="Not separately disclosed.",
                period_end=None,
                evidence_ids=[],
            ),
        ],
        working_hypothesis={
            "statement": {
                "text": "Cross-border volume lifts growth.",
                "evidence_ids": [],
            },
            "affected_assumptions": ["revenue_growth", "discount_rate"],
            "strongest_alternative_explanation": {
                "text": "Pricing drove growth.",
                "evidence_ids": [],
            },
            "status": "untested",
        },
    )


def _valuation() -> ThesisValuation:
    years = [
        {
            "year": year,
            "revenue_growth": 0.03,
            "operating_margin": 0.2,
            "tax_rate": 0.21,
            "depreciation_and_amortization_to_revenue": 0.04,
            "capital_expenditures_to_revenue": 0.05,
            "change_in_working_capital_to_revenue": 0.01,
        }
        for year in range(1, 6)
    ]
    return ThesisValuation.model_validate(
        {
            "applicability": "applicable",
            "historical_base": [],
            "assumptions": {
                "config_version": "policy-v1",
                "values": {
                    "discount_rate": 0.1,
                    "terminal_growth_rate": 0.02,
                    "forecast_years": years,
                },
            },
            "reference_price": {
                "value": 10,
                "as_of": CLOSED_AS_OF.isoformat(),
                "evidence_ids": ["price:fake:EXM"],
            },
            "calculated_results": {
                "forecast_fcff": [MISSING] * 5,
                "terminal_value": MISSING,
                "enterprise_value": MISSING,
                "equity_value": MISSING,
                "intrinsic_value_per_share": MISSING,
                "upside_downside": MISSING,
            },
            "sensitivity": [
                {
                    "discount_rate": 0.09,
                    "terminal_growth_rate": 0.02,
                    "intrinsic_value_per_share": {"value": 12.0},
                },
                {
                    "discount_rate": 0.11,
                    "terminal_growth_rate": 0.02,
                    "intrinsic_value_per_share": {"value": 8.0},
                },
            ],
            "price_implied_view": None,
            "price_implied_unavailable_reason": "Not calculated in this fixture.",
            "historical_multiples": [],
            "limitations": [],
        }
    )


def _calendar(observed=CLOSED_AS_OF) -> MarketCalendarEvidence:
    return MarketCalendarEvidence(
        evidence_id="calendar:fake:EXM:earnings_date:2026-07-30",
        url="https://example.test/quote",
        retrieved_at=observed,
        provider="fake",
        event="earnings_date",
        event_date=date(2026, 7, 30),
        observed_at=observed,
    )


def _analysis_input(*, earnings: bool = False) -> dict[str, Any]:
    prepared = _prepared()
    if earnings:
        prepared = prepared.model_copy(
            update={
                "market_data": PreparedMarketData(
                    provider="fake",
                    quote=None,
                    daily_history=[],
                    history_evidence=None,
                    next_earnings=_calendar(),
                )
            }
        )
    return {
        "asset": "EXM",
        "research_id": "r1",
        "as_of": CLOSED_AS_OF,
        "prepared_data": prepared,
        "asset_overview": _overview(),
        "valuation": _valuation(),
    }


def _exposure(**changes: Any) -> dict[str, Any]:
    values = {
        "affected_business_line": "payment network",
        "materiality": "material",
        "basis": "The deal adds revenue against a 75% revenue line.",
        "undisclosed": [],
        "evidence_ids": ["E1"],
    }
    return values | changes


def test_baseline_block_renders_exposure_assumptions_and_model_range():
    block = build_baseline_block(_overview(), _valuation())
    assert "- Payment network: 75% of revenue (period ending 2025-12-31)" in block.text
    assert "- Services: share unavailable (Not separately disclosed.)" in block.text
    assert "Working hypothesis (untested): Cross-border volume" in block.text
    assert "revenue_growth by year: 3%, 3%, 3%, 3%, 3%" in block.text
    assert "discount_rate: 10%; terminal_growth_rate: 2%" in block.text
    assert "Model range: $8.00 to $12.00 per share" in block.text
    assert "Reference price: $10.00" in block.text
    assert {75.0, 3.0, 20.0, 10.0, 2.0} <= block.computed_percentages


def test_finalize_exposure_checks_the_line_and_the_judgment_evidence():
    exposure_map = _overview().exposure_map
    matched, notes = finalize_exposure(
        ExposureDraft(**_exposure(evidence_ids=["sec-chunk:event"])), exposure_map
    )
    assert matched.affected_business_line == "Payment network"
    assert matched.evidence_ids == ["sec-chunk:event", "sec-chunk:line-table"]
    assert matched.materiality == "material" and notes == []

    unknown, notes = finalize_exposure(
        ExposureDraft(**_exposure(affected_business_line="Crypto", evidence_ids=[])),
        exposure_map,
    )
    assert unknown.affected_business_line is None
    # The judgment had no evidence of its own, so it cannot stand.
    assert unknown.materiality == "undetermined"
    assert unknown.evidence_ids == []
    assert len(notes) == 2


def _catalyst(**changes: Any) -> dict[str, Any]:
    values = {
        "title": "Acquisition of Example Data",
        "disclosed_event": "The company agreed to acquire Example Data.",
        "event_date": None,
        "status": "conditional",
        "direction": "positive",
        "potential_business_impact": "Could add data services revenue.",
        "exposure": _exposure(),
        "linked_assumptions": ["revenue_growth", "revenue_growth"],
        "horizon": "After closing, expected next year.",
        "evidence_ids": ["E1", "F1"],
    }
    return values | changes


def _catalysts_graph(model: _Model, retrieval: _Retrieval) -> ThesisCatalystsGraph:
    return ThesisCatalystsGraph(
        SectionRetriever(retrieval, _Metadata(), top_k=2),  # type: ignore[arg-type]
        _packer(window=20000),
        ThesisCatalystsPromptBuilder(),
        model,  # type: ignore[arg-type]
        policy=POLICY,
    )


async def test_catalysts_graph_checks_drafts_and_adds_the_earnings_date():
    retrieval = _Retrieval()
    payload = {
        "catalysts": [
            _catalyst(),
            _catalyst(
                title="Margin program",
                potential_business_impact="Lifts margin by 37%.",
            ),
            _catalyst(title="Invented", evidence_ids=["E99"]),
        ]
    }
    model = _Model(payload, payload)
    output = await _catalysts_graph(model, retrieval).ainvoke(
        _analysis_input(earnings=True)
    )

    assert retrieval.questions == list(ThesisCatalystsPromptBuilder.questions)
    prompt = model.prompts[0]
    assert "## Baseline (background; never cite it)" in prompt
    # The checklist is repeated after the excerpts, where small models look last.
    assert prompt.index("## SEC filing excerpts") < prompt.index(
        "## Before you answer, check"
    )
    assert "Link no input for financing events" in prompt
    assert "Payment network: 75% of revenue" in prompt
    assert "[E1]" in prompt and "[F1] revenue" in prompt
    assert "Cite only these labels" in model.prompts[1]

    catalysts = output["result"]
    assert [c.title for c in catalysts] == [
        "Acquisition of Example Data",
        "Next scheduled earnings report",
    ]
    deal, earnings = catalysts
    records = {record.evidence_id: record for record in output["evidence"]}
    assert deal.evidence_ids[0] == filing_evidence_id("chunk-1")
    assert deal.disclosed_on == max(records[ref].filed_on for ref in deal.evidence_ids)
    assert deal.linked_assumptions == ["revenue_growth"]
    assert deal.exposure.affected_business_line == "Payment network"
    assert "sec-chunk:line-table" in deal.exposure.evidence_ids

    assert earnings.event_date == date(2026, 7, 30)
    assert earnings.exposure.materiality == "undetermined"
    # A company's report does not reveal the discount rate.
    assert earnings.linked_assumptions == ["revenue_growth", "operating_margin"]
    assert _calendar().evidence_id in records

    notes = output["dropped_claims"]
    assert any("37%" in note for note in notes)
    assert any("'Invented': no supplied evidence" in note for note in notes)
    assert all(note.startswith("catalysts: ") for note in notes)


def _risk(**changes: Any) -> dict[str, Any]:
    values = {
        "observable_risk": "Regulators may cap interchange fees.",
        "open_question": "Timing and scope of any cap are unknown.",
        "affected_assumptions": ["operating_margin"],
        "exposure": _exposure(materiality="undetermined", evidence_ids=[]),
        "reassessment_signals": ["A final rule on interchange fees."],
        "evidence_ids": ["E2"],
    }
    return values | changes


def _risks(request: str | None = None, **risk: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "risks": [
            _risk(**risk),
            _risk(observable_risk="Generic", reassessment_signals=[]),
        ],
        "thesis_gaps": [
            {"text": "Segment margins are not disclosed.", "evidence_ids": []}
        ],
    }
    payload["evidence_request"] = request
    return payload


def _risks_graph(model: _Model, retrieval: _Retrieval) -> ThesisRisksGraph:
    return ThesisRisksGraph(
        SectionRetriever(retrieval, _Metadata(), top_k=2),  # type: ignore[arg-type]
        _packer(window=20000),
        ThesisRisksPromptBuilder(),
        model,  # type: ignore[arg-type]
        policy=POLICY,
    )


async def test_risks_graph_runs_one_evidence_request_round():
    retrieval = _Retrieval()
    final = _risks(observable_risk="Two customers account for most revenue.")
    del final["evidence_request"]
    # Requested excerpts interleave by rank: the new top result becomes E2.
    final["risks"][0]["evidence_ids"] = ["E2"]
    model = _Model(_risks("Which customers exceed 10% of revenue?"), final)
    output = await _risks_graph(model, retrieval).ainvoke(_analysis_input())

    questions = list(ThesisRisksPromptBuilder.questions)
    assert retrieval.questions == [*questions, "Which customers exceed 10% of revenue?"]
    assert len(model.prompts) == 2
    assert "evidence_request: if one missing excerpt" in model.prompts[0]
    follow_up = model.prompts[1]
    assert "You asked for more evidence" in follow_up
    assert "evidence_request: if" not in follow_up
    assert "Excerpt for question 6." in follow_up

    result = output["result"]
    assert isinstance(result, ThesisRisksAndInvalidation)
    assert [r.observable_risk for r in result.risks] == [
        "Two customers account for most revenue."
    ]
    assert result.risks[0].evidence_ids == [filing_evidence_id("chunk-6")]
    assert result.thesis_gaps[0].evidence_ids == []
    notes = output["dropped_claims"]
    assert any("added 1 excerpts; regenerated once" in note for note in notes)
    assert any("'Generic': no reassessment signals" in note for note in notes)
    assert {r.evidence_id for r in output["evidence"]} == {
        filing_evidence_id("chunk-6")
    }


class _RepeatingRetrieval(_Retrieval):
    """Answers a sixth question with an excerpt the prompt already has."""

    async def retrieve(self, request: FilingRetrievalRequest) -> FilingEvidenceBundle:
        if len(self.questions) < len(ThesisRisksPromptBuilder.questions):
            return await super().retrieve(request)
        self.questions.append(request.question)
        return _bundle(
            request.question, [_excerpt(1, "chunk-1", "Excerpt for question 1.")]
        )


async def test_risks_request_without_new_excerpts_keeps_the_first_answer():
    retrieval = _RepeatingRetrieval()
    model = _Model(_risks("Anything else?"))
    output = await _risks_graph(model, retrieval).ainvoke(_analysis_input())
    assert len(model.prompts) == 1
    assert output["result"].risks[0].evidence_ids == [filing_evidence_id("chunk-2")]
    assert any("found no new excerpts" in n for n in output["dropped_claims"])


async def test_risks_without_a_request_make_one_call():
    retrieval = _Retrieval()
    model = _Model(_risks(None))
    output = await _risks_graph(model, retrieval).ainvoke(_analysis_input())
    assert len(model.prompts) == 1
    assert len(retrieval.questions) == len(ThesisRisksPromptBuilder.questions)
    assert len(output["result"].risks) == 1


def test_calendar_evidence_is_valid_only_on_the_as_of_day():
    def catalysts(observed):
        return [_earnings_catalyst(_calendar(observed), _overview())]

    empty = ThesisRisksAndInvalidation(risks=[], thesis_gaps=[])
    same_day = check_consistency(
        catalysts(CLOSED_AS_OF + timedelta(hours=1)),
        empty,
        [_calendar(CLOSED_AS_OF + timedelta(hours=1))],
        CLOSED_AS_OF,
    )
    assert len(same_day.catalysts) == 1
    next_day = check_consistency(
        catalysts(CLOSED_AS_OF + timedelta(days=1)),
        empty,
        [_calendar(CLOSED_AS_OF + timedelta(days=1))],
        CLOSED_AS_OF,
    )
    assert next_day.catalysts == []
    assert "published after as_of" in next_day.dropped_claims[0]
