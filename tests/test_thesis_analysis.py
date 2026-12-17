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
    ConsensusFigure,
    GuidanceItem,
    MarketCalendarEvidence,
    ThesisAssetOverview,
    ThesisRisksAndInvalidation,
)
from app.domain.schemas.market_expectations import TargetSummary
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
            "affected_items": ["revenue_next_year", "eps_next_year"],
            "strongest_alternative_explanation": {
                "text": "Pricing drove growth.",
                "evidence_ids": [],
            },
            "status": "untested",
        },
    )


def _consensus() -> list[ConsensusFigure]:
    def figure(item: str, unit: str, average: float, growth: float | None):
        return ConsensusFigure(
            item=item,
            fiscal_year=2026,
            unit=unit,
            average=average,
            low=average * 0.9,
            high=average * 1.1,
            analysts=20,
            growth=growth,
            evidence_ids=["expectations:fake:EXM:analyst_estimates"],
        )

    return [
        figure("revenue_current_year", "USD", 2.5e10, 0.12),
        figure("eps_current_year", "USD_per_share", 15.2, -0.032),
    ]


def _guidance() -> list[GuidanceItem]:
    return [
        GuidanceItem(
            metric="revenue",
            statement="Net revenue growth in the low teens.",
            period="FY2026",
            fiscal_year=2026,
            unit="growth_rate",
            vs_consensus=0.009,
            evidence_ids=["sec-chunk:guidance"],
        )
    ]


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
        "consensus": _consensus(),
        "guidance": [],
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


def test_baseline_block_renders_exposure_consensus_and_guidance():
    targets = TargetSummary(
        firms=9,
        window_days=365,
        median=12.0,
        bear=10.0,
        bull=14.0,
        high=15.0,
        low=8.0,
        latest_by_firm=[],
    )
    block = build_baseline_block(
        _overview(), _consensus(), _guidance(), targets=targets, price=10.0
    )
    assert "- Payment network: 75% of revenue (period ending 2025-12-31)" in block.text
    assert "- Services: share unavailable (Not separately disclosed.)" in block.text
    assert "Working hypothesis (untested): Cross-border volume" in block.text
    assert "Consensus items it affects: revenue_next_year, eps_next_year" in block.text
    assert (
        "- revenue_current_year (FY2026): $25.00 billion, +12% vs FY2025; 20 "
        "analysts, range $22.50 billion to $27.50 billion" in block.text
    )
    assert "- eps_current_year (FY2026): $15.20 per share, -3.2% vs FY2025" in (
        block.text
    )
    assert "midpoint +0.9% vs consensus" in block.text
    assert "median $12.00, bear $10.00, bull $14.00; reference price $10.00" in (
        block.text
    )
    # Magnitudes: a claim says "fell 3.2%", never "-3.2%".
    assert {75.0, 12.0, 3.2, 0.9} <= block.computed_percentages


def test_baseline_block_says_when_there_is_no_consensus():
    block = build_baseline_block(_overview(), [], [])
    assert "no consensus available; link no item" in block.text
    assert "Analyst price targets" not in block.text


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
        "linked_items": ["revenue_next_year", "revenue_next_year"],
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
    assert "financing event links only the EPS items" in prompt
    assert "revenue_current_year (FY2026): $25.00 billion" in prompt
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
    assert deal.linked_items == ["revenue_next_year"]
    assert deal.exposure.affected_business_line == "Payment network"
    assert "sec-chunk:line-table" in deal.exposure.evidence_ids

    assert earnings.event_date == date(2026, 7, 30)
    assert earnings.exposure.materiality == "undetermined"
    # A results report updates every consensus figure that exists.
    assert earnings.linked_items == ["revenue_current_year", "eps_current_year"]
    assert _calendar().evidence_id in records

    notes = output["dropped_claims"]
    assert any("37%" in note for note in notes)
    assert any("'Invented': no supplied evidence" in note for note in notes)
    assert all(note.startswith("catalysts: ") for note in notes)


def _risk(**changes: Any) -> dict[str, Any]:
    values = {
        "observable_risk": "Regulators may cap interchange fees.",
        "open_question": "Timing and scope of any cap are unknown.",
        "affected_items": ["eps_next_year"],
        "exposure": _exposure(materiality="undetermined", evidence_ids=[]),
        "invalidation_signals": [
            {
                "signal": "A final rule on interchange fees.",
                "direction_if_seen": "below",
                "form": "8-K",
                "item": "8.01",
            },
            {
                "signal": "Results miss on lower fee income.",
                "direction_if_seen": "below",
                "form": "8-K",
                "item": "2.02",
            },
        ],
        "evidence_ids": ["E2"],
    }
    return values | changes


def _risks(request: str | None = None, **risk: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "risks": [
            _risk(**risk),
            _risk(observable_risk="Generic", invalidation_signals=[]),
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
    assert any("'Generic': no invalidation signals" in note for note in notes)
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
        return [_earnings_catalyst(_calendar(observed), _consensus())]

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
