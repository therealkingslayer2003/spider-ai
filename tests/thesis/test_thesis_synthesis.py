"""Position metrics, T5 stances and synthesis, T6 assembly, persistence."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.core.exceptions import ServiceError
from app.domain.schemas.asset_thesis import (
    AssetThesisRequest,
    ConsensusFigure,
    ConsensusFreshness,
    ConsensusSignal,
    MarketPriceEvidence,
    PositionMetric,
    StanceComparison,
    StockAssetThesis,
    ThesisFinancialInput,
    ThesisMarketExpectations,
)
from app.domain.schemas.market_expectations import AnalystEstimate
from app.domain.schemas.thesis_data import (
    MarketQuote,
    PreparedFinancials,
    PreparedMarketData,
    PriceBar,
)
from app.infrastructure.db.dao import ThesisResearchArtifactDao
from app.infrastructure.db.database import Database
from app.workflows.asset_thesis.assembly import assemble_thesis
from app.workflows.asset_thesis.consensus.comparison import compare_items, describe
from app.workflows.asset_thesis.consensus.freshness import FreshnessPolicy
from app.workflows.asset_thesis.consensus.signals import (
    SignalPolicy,
    build_signals,
    confidence_limit,
)
from app.workflows.asset_thesis.consensus.stances import (
    StanceDraft,
    StancePolicy,
    finalize_stance,
)
from app.workflows.asset_thesis.graph import AssetThesisGraph
from app.workflows.asset_thesis.persistence import ThesisArtifactPersistenceService
from app.workflows.asset_thesis.position import compute_position_metrics
from app.workflows.asset_thesis.prompts.stance import ThesisStancePromptBuilder
from app.workflows.asset_thesis.prompts.synthesis import ThesisSynthesisPromptBuilder
from app.workflows.asset_thesis.runner import AssetThesisGraphRunner
from app.workflows.asset_thesis.synthesis.inputs import (
    Findings,
    render_stance_inputs,
)
from app.workflows.asset_thesis.synthesis.metric_text import describe_metric
from app.workflows.asset_thesis.synthesis.service import (
    ThesisSynthesisService,
)
from tests.thesis.test_asset_thesis import (  # noqa: F401  (pytest fixtures)
    analysis_mocks,
    prepared_data,
    thesis_payload,
)
from tests.thesis.test_thesis_overview import POLICY, _Model

AS_OF = datetime(2026, 9, 27, 12, tzinfo=UTC)
CIK = "0000000123"
SIGNALS = SignalPolicy(
    min_revisions=5,
    revision_balance=0.4,
    max_growth_gap=0.15,
    growth_tolerance=0.01,
    margin_tolerance=0.005,
)


def _fact(metric: str, end: str, value: float, *, quarter: bool = False):
    end_day = date.fromisoformat(end)
    start = end_day - timedelta(days=90 if quarter else 364)
    return ThesisFinancialInput(
        metric=metric,
        value=value,
        period_start=None
        if metric in {"total_debt", "cash_and_cash_equivalents"}
        else start,
        period_end=end_day,
        unit="USD",
        evidence_ids=[f"fact-{metric}-{end}"],
    )


def _financials() -> PreparedFinancials:
    return PreparedFinancials(
        normalizer_version="test",
        issuer_cik=CIK,
        latest_periodic_accession=None,
        fiscal_year_ends=[date(2025, 12, 31), date(2024, 12, 31)],
        annual=[
            _fact("revenue", "2025-12-31", 120),
            _fact("revenue", "2024-12-31", 100),
            _fact("operating_income", "2025-12-31", 30),
            _fact("net_cash_from_operating_activities", "2025-12-31", 40),
            _fact("capital_expenditures", "2025-12-31", 10),
        ],
        balance_sheet=[
            _fact("total_debt", "2025-12-31", 50),
            _fact("cash_and_cash_equivalents", "2025-12-31", 20),
        ],
        quarterly=[
            _fact("revenue", "2026-06-30", 33, quarter=True),
            _fact("revenue", "2025-06-30", 30, quarter=True),
            _fact("operating_income", "2026-06-30", 9, quarter=True),
            _fact("operating_income", "2025-06-30", 6, quarter=True),
            _fact("net_income", "2026-06-30", 6, quarter=True),
            _fact("net_income", "2025-06-30", 5, quarter=True),
        ],
        evidence=[],
        reports_us_gaap=True,
        reports_usd=True,
    )


def _market() -> PreparedMarketData:
    def evidence(evidence_id: str) -> MarketPriceEvidence:
        return MarketPriceEvidence(
            evidence_id=evidence_id,
            url="https://example.test/quote",
            retrieved_at=AS_OF,
            provider="test",
            price_as_of=AS_OF,
        )

    today = AS_OF.date()
    bars = []
    for offset in range(400, -1, -1):
        day = today - timedelta(days=offset)
        close = 100.0
        if offset == 380:
            close = 200.0  # outside the 52-week window
        elif offset == 100:
            close = 150.0
        elif offset == 50:
            close = 80.0
        dividend = 1.0 if offset in {200, 20} else 0.0
        bars.append(PriceBar(day=day, close=close, dividend=dividend))
    return PreparedMarketData(
        provider="test",
        quote=MarketQuote(
            price=120,
            price_as_of=AS_OF,
            basis="daily_close",
            evidence=evidence("quote-example"),
        ),
        daily_history=bars,
        history_evidence=evidence("history-example"),
    )


def _market_expectations(thesis_payload, **changes) -> ThesisMarketExpectations:  # noqa: F811
    payload = thesis_payload["market_expectations"] | {
        "analyst_targets": {
            "firms": 9,
            "window_days": 365,
            "low": 8,
            "high": 15,
            "median": 12,
            "bear": 10,
            "bull": 14,
            "latest_by_firm": [],
        },
        "readings": [
            {
                "name": "consensus_revenue_growth_current_year",
                "value": 0.05,
                "unit": "ratio",
                "period": "FY2026e vs FY2025",
                "evidence_ids": ["estimates-example"],
            },
            {
                "name": "options_implied_move",
                "value": None,
                "unit": "ratio",
                "unavailable_reason": "No two-sided option quotes.",
            },
        ],
    }
    return ThesisMarketExpectations.model_validate(payload | changes)


def _by_name(metrics) -> dict[str, Any]:
    return {metric.metric: metric for metric in metrics}


def test_position_metrics_compute_each_reading(thesis_payload, prepared_data):  # noqa: F811
    prepared = prepared_data.model_copy(
        update={"financials": _financials(), "market_data": _market()}
    )
    metrics = compute_position_metrics(
        prepared, _market_expectations(thesis_payload), AS_OF
    )

    health = _by_name(metrics.business_health)
    assert health["revenue_growth_latest_fiscal_year"].value == pytest.approx(0.2)
    assert health["operating_margin_latest_fiscal_year"].value == pytest.approx(0.25)
    assert health["free_cash_flow_latest_fiscal_year"].value == 30
    assert health["free_cash_flow_margin_latest_fiscal_year"].value == 0.25
    assert health["net_debt_latest"].value == 30
    assert health["net_debt_to_operating_income"].value == 1.0
    dilution = health["share_count_change_one_year"]
    assert (
        dilution.value is None and "share-count history" in dilution.unavailable_reason
    )
    assert health["net_debt_latest"].evidence_ids == [
        "fact-total_debt-2025-12-31",
        "fact-cash_and_cash_equivalents-2025-12-31",
    ]

    expectations = _by_name(metrics.expectations)
    assert expectations["reference_price"].value == 10
    assert expectations["analyst_median_target"].value == 12
    growth = expectations["consensus_revenue_growth_current_year (FY2026e vs FY2025)"]
    assert growth.value == 0.05 and growth.evidence_ids == ["estimates-example"]
    implied = expectations["options_implied_move"]
    assert implied.value is None
    assert implied.unavailable_reason == "No two-sided option quotes."

    recent = _by_name(metrics.recent_changes)
    assert recent["quarter_revenue_growth_year_over_year"].value == pytest.approx(0.1)
    assert recent["quarter_operating_income_growth_year_over_year"].value == (
        pytest.approx(0.5)
    )
    assert recent["quarter_operating_margin_prior_year"].value == pytest.approx(0.2)

    price = _by_name(metrics.price_context)
    assert price["high_52_week_close"].value == 150  # the older 200 is excluded
    assert price["low_52_week_close"].value == 80
    assert price["drawdown_from_52_week_high"].value == pytest.approx(-0.2)
    assert price["position_in_52_week_range"].value == pytest.approx(40 / 70)
    assert price["dividends_per_share_trailing_12_months"].value == 2
    assert price["dividend_yield_trailing_12_months"].value == pytest.approx(2 / 120)
    assert {20.0, 5.0} <= {round(v, 1) for v in metrics.ratio_percentages()}


def test_position_metrics_explain_missing_inputs(thesis_payload, prepared_data):  # noqa: F811
    market = ThesisMarketExpectations.model_validate(
        thesis_payload["market_expectations"]
    )
    metrics = compute_position_metrics(prepared_data, market, AS_OF)

    for reading in ("business_health", "recent_changes", "price_context"):
        for metric in getattr(metrics, reading):
            assert metric.value is None and metric.unavailable_reason
            assert metric.evidence_ids == []
    expectations = _by_name(metrics.expectations)
    assert expectations["reference_price"].value == 10
    target = expectations["analyst_median_target"]
    assert target.value is None and "No analyst" in target.unavailable_reason


def _labels(thesis, market, metrics) -> dict[str, str]:
    """Evidence ID -> label; every prompt starts with the business description."""
    findings = Findings(
        thesis.asset_overview,
        market,
        metrics,
        thesis.current_catalysts,
        thesis.thesis_risks_and_invalidation,
        thesis.sources_and_evidence,
    )
    inputs = render_stance_inputs(findings, market.consensus[0], StanceComparison(), [])
    return {r.evidence_id: label for label, r in inputs.registry._records.items()}


def _service(model: _Model) -> ThesisSynthesisService:
    return ThesisSynthesisService(
        model,  # type: ignore[arg-type]
        ThesisStancePromptBuilder(),
        ThesisSynthesisPromptBuilder(),
        policy=POLICY,
        stance_policy=StancePolicy(min_analysts=3, guidance_tolerance=0.02),
        signal_policy=SIGNALS,
    )


def _thesis_draft(claim: dict[str, Any], **changes: Any) -> dict[str, Any]:
    names = ("what_it_does", "what_the_price_reflects", "the_case", "what_to_watch")
    return {name: claim for name in names} | changes


def _point(text: str, *labels: str, **changes: Any) -> dict[str, Any]:
    return {
        "fact": {"text": text, "evidence_ids": list(labels)},
        "effect": "That could hold growth back.",
        "weight": "heavy",
    } | changes


def _stance(stance: str, label: str, **changes: Any) -> dict[str, Any]:
    """A draft whose winning side has one sourced point."""
    side = "case_below" if stance == "below" else "case_above"
    return {
        "case_above": [_point("Demand could grow.", label, weight="light")],
        "case_below": [_point("Demand could weaken.", label, weight="light")],
        "weighing": "Slower renewals could hold growth back.",
        "stance": stance,
        "confidence": "medium",
        "would_change_if": None,
        side: [_point("Renewals slowed.", label)],
    } | changes


def _eps_figure() -> dict[str, Any]:
    return {
        "item": "eps_next_year",
        "fiscal_year": 2027,
        "unit": "USD_per_share",
        "average": 2.1,
        "low": 1.9,
        "high": 2.3,
        "analysts": 2,
        "growth": None,
        "evidence_ids": ["estimates-example"],
    }


async def test_synthesis_checks_each_stance_and_replaces_claims_failing_checks(
    thesis_payload,  # noqa: F811
    prepared_data,  # noqa: F811
):
    thesis = StockAssetThesis.model_validate(thesis_payload)
    market = _market_expectations(
        thesis_payload,
        consensus=[
            thesis_payload["market_expectations"]["consensus"][0],
            _eps_figure(),
        ],
        freshness={
            "label": "catching_up",
            "explanation": "The price moved after a contract loss; 2 of 9 firms "
            "updated their targets.",
        },
    )
    thesis = thesis.model_copy(update={"market_expectations": market})
    prepared = prepared_data.model_copy(update={"financials": _financials()})
    metrics = compute_position_metrics(prepared, market, AS_OF)
    labels = _labels(thesis, market, metrics)
    filing = labels["filing-2025-business"]
    model = _Model(
        _stance(
            "below",
            filing,
            case_above=[
                _point("Prices of add-ons rise 5.0%.", labels["estimates-example"]),
                _point("Churn was 77.7%.", filing),
            ],
            case_below=[
                _point(f"Renewals are slowing ({filing})."),
                _point("Demand could weaken.", filing, weight="light"),
            ],
            weighing="That could hold back revenue_next_year.",
            would_change_if={
                "signal": "Results show renewals recovering.",
                "direction_if_seen": "above",
                "form": "8-K",
                "item": "2.02",
            },
        ),
        {
            "investment_thesis": _thesis_draft(
                {"text": "It sells software.", "evidence_ids": [filing]},
                the_case={
                    "text": "The stock looks undervalued.",
                    "evidence_ids": [filing],
                },
                what_to_watch={"text": "Watch renewals.", "evidence_ids": []},
            ),
            "business_health_summary": {
                "text": "Revenue grew 20.0% in the latest fiscal year.",
                "evidence_ids": [],
            },
            "expectations_summary": {
                "text": "Analysts expect 5.0% growth.",
                "evidence_ids": [],
            },
            "recent_changes_summary": {
                "text": "Quarterly revenue rose 99.9%.",
                "evidence_ids": [],
            },
            "price_context_summary": {
                "text": "Price history is unavailable.",
                "evidence_ids": [],
            },
        },
    )

    outcome = await _service(model).synthesize(
        asset="EXAMPLE",
        as_of=AS_OF,
        prepared=prepared,
        overview=thesis.asset_overview,
        market=market,
        metrics=metrics,
        catalysts=[],
        risks=thesis.thesis_risks_and_invalidation,
        evidence=thesis.sources_and_evidence,
    )

    # Two analysts cover EPS, so the model is asked about revenue only.
    stance_prompt, prompt = model.prompts
    assert "Costs, legal charges, financing and net income do not" in stance_prompt
    assert "ended 2025-12-31): 20.0%" in stance_prompt
    assert "Operating margin in" not in stance_prompt
    assert "Our stance: below, low confidence." in prompt
    assert "- revenue_next_year (FY2027): $110, +5.0% vs FY2026; 5 analysts" in prompt
    assert "## Consensus freshness (catching_up)" in prompt
    assert "- Revenue growth in FY2025 (year ended 2025-12-31): 20.0%" in prompt
    assert "watch: Disclosure of material contract losses (8-K item 1.02)" in prompt

    overview = outcome.short_thesis_overview
    revenue, eps = overview.stances
    assert (revenue.stance, revenue.check.status) == ("below", "kept")
    assert {"estimates-example", "filing-2025-business"} <= set(
        revenue.reasoning.evidence_ids
    )
    # Labels and item IDs leave the prose; the label still counts as a citation.
    # What could happen may be argued, but it is labelled as an inference.
    assert [(p.claim.text, p.kind) for p in revenue.case_below] == [
        ("Renewals are slowing.", "fact"),
        ("Demand could weaken.", "inference"),
    ]
    assert [p.claim.text for p in revenue.case_above] == [
        "Prices of add-ons rise 5.0%."
    ]
    assert revenue.reasoning.text == "That could hold back next year's revenue."
    # No computed signal backs the stance, so it keeps its direction at low confidence.
    assert revenue.confidence == "low"
    assert revenue.would_change_if.where.form == "8-K"
    assert revenue.resolves_on == "revenue in the FY2027 10-K"
    # A consensus still catching up adds a note but does not change the stance.
    assert "Confidence lowered from medium to low" in revenue.check.notes[0]
    assert "may not yet reflect recent events" in revenue.check.notes[1]
    assert (eps.stance, eps.check.status) == ("unclear", "downgraded")
    assert "only 2 analysts cover it" in eps.check.notes[0]
    assert eps.resolves_on == "EPS in the FY2027 10-K"

    # The sentence with a valuation word and the one without a source are dropped.
    assert overview.investment_thesis.text == "It sells software. It sells software."
    assert overview.investment_thesis.evidence_ids == ["filing-2025-business"]
    assert len(overview.investment_thesis_points) == 2
    assert overview.principal_limitations[0].text == (
        "Fewer than 3 analysts cover the consensus for FY2027 EPS, so the thesis "
        "takes no stance there."
    )
    position = outcome.current_position
    assert position.business_health.summary.text.startswith("Revenue grew 20.0%")
    assert position.expectations.summary.text == "Analysts expect 5.0% growth."
    assert position.recent_changes.summary.text.startswith("The computed figures")
    assert position.business_health.metrics == metrics.business_health
    assert len(outcome.notes) == 5
    assert any("valuation word 'undervalued'" in note for note in outcome.notes)
    assert any("eps_next_year: no stance downgraded" in note for note in outcome.notes)


async def test_synthesis_rejects_placeholders_and_checks_guidance(
    thesis_payload,  # noqa: F811
    prepared_data,  # noqa: F811
):
    thesis = StockAssetThesis.model_validate(thesis_payload)
    eps = _eps_figure() | {"analysts": 8}
    market = _market_expectations(
        thesis_payload,
        consensus=[thesis_payload["market_expectations"]["consensus"][0], eps],
        guidance=[
            {
                "metric": "revenue",
                "statement": "Revenue of $118 for fiscal 2027.",
                "period": "FY2027",
                "fiscal_year": 2027,
                "low": 118,
                "high": 118,
                "unit": "USD",
                "vs_consensus": 0.073,
                "evidence_ids": ["filing-2025-business"],
            }
        ],
    )
    claim = {"text": "Plain summary.", "evidence_ids": []}
    filing = _labels(
        thesis, market, compute_position_metrics(prepared_data, market, AS_OF)
    )["filing-2025-business"]
    model = _Model(
        _stance("below", filing),
        _stance(
            "below", filing, case_below=[_point("It lost [share] of sales.", filing)]
        ),
        {
            "investment_thesis": _thesis_draft(claim),
            "business_health_summary": claim,
            "expectations_summary": claim,
            "recent_changes_summary": claim,
            "price_context_summary": claim,
        },
    )
    outcome = await _service(model).synthesize(
        asset="EXAMPLE",
        as_of=AS_OF,
        prepared=prepared_data,
        overview=thesis.asset_overview,
        market=market,
        metrics=compute_position_metrics(prepared_data, market, AS_OF),
        catalysts=[],
        risks=thesis.thesis_risks_and_invalidation,
        evidence=thesis.sources_and_evidence,
    )

    assert "midpoint +7.3% vs consensus" in model.prompts[0]
    revenue, eps_stance = outcome.short_thesis_overview.stances
    assert revenue.stance == "unclear"
    assert "contradicts 'below'" in revenue.check.notes[0]
    # Placeholder text copied from a prompt is never a fact.
    assert eps_stance.stance == "unclear" and eps_stance.case_below == []
    assert any("placeholder" in note for note in outcome.notes)


def test_a_stance_draft_must_argue_both_sides():
    schema = StanceDraft.model_json_schema()
    names = list(schema["properties"])
    assert names[:4] == ["case_above", "case_below", "weighing", "stance"]
    assert all(schema["properties"][side]["minItems"] == 1 for side in names[:2])


async def test_the_view_on_revenue_reaches_the_eps_prompt(
    thesis_payload,  # noqa: F811
    prepared_data,  # noqa: F811
):
    thesis = StockAssetThesis.model_validate(thesis_payload)
    market = _market_expectations(
        thesis_payload,
        consensus=[
            thesis_payload["market_expectations"]["consensus"][0],
            _eps_figure() | {"analysts": 8},
        ],
    )
    metrics = compute_position_metrics(prepared_data, market, AS_OF)
    filing = _labels(thesis, market, metrics)["filing-2025-business"]
    claim = {"text": "Plain summary.", "evidence_ids": []}
    model = _Model(
        _stance("below", filing),
        _stance("below", filing),
        {
            "investment_thesis": _thesis_draft(claim),
            "business_health_summary": claim,
            "expectations_summary": claim,
            "recent_changes_summary": claim,
            "price_context_summary": claim,
        },
    )
    await _service(model).synthesize(
        asset="EXAMPLE",
        as_of=AS_OF,
        prepared=prepared_data,
        overview=thesis.asset_overview,
        market=market,
        metrics=metrics,
        catalysts=[],
        risks=thesis.thesis_risks_and_invalidation,
        evidence=thesis.sources_and_evidence,
    )
    revenue_prompt, eps_prompt, _ = model.prompts
    assert "Our view on revenue" not in revenue_prompt
    assert "same year: below the consensus, low confidence." in eps_prompt


def _figure(item: str = "revenue_current_year", **changes: Any) -> ConsensusFigure:
    values = {
        "item": item,
        "fiscal_year": 2026,
        "unit": "USD" if item.startswith("revenue") else "USD_per_share",
        "average": 132,
        "low": 130,
        "high": 134,
        "analysts": 9,
        "growth": 0.1,
        "evidence_ids": ["estimates-example"],
    }
    return ConsensusFigure.model_validate(values | changes)


def _year_to_date(current: float, prior: float) -> PreparedFinancials:
    def months(end: str, value: float) -> ThesisFinancialInput:
        item = _fact("revenue", end, value)
        return item.model_copy(
            update={"period_start": date(item.period_end.year, 1, 1)}
        )

    return _financials().model_copy(
        update={
            "year_to_date": [
                months("2026-06-30", current),
                months("2025-06-30", prior),
            ]
        }
    )


def test_comparison_turns_year_to_date_into_the_growth_still_needed(prepared_data):  # noqa: F811
    def compare(current: float, figure: ConsensusFigure | None = None):
        prepared = prepared_data.model_copy(
            update={"financials": _year_to_date(current, 60)}
        )
        figure = figure or _figure()
        return compare_items(prepared, [figure], [], guidance_tolerance=0.02)[
            figure.item
        ]

    # 120 last year, 60 of it in the first half; 63 so far, so 69 is left.
    behind = compare(63)
    assert behind.months_reported == 6
    assert behind.reported_growth == pytest.approx(0.05)
    assert behind.needed_growth == pytest.approx(69 / 60 - 1)
    assert behind.pace == "behind"
    assert compare(66).pace == "on_pace"
    assert compare(69).pace == "ahead"
    [line] = describe(behind)
    assert "First 6 months: +5.0% growth" in line
    assert "the remaining 6 months must show +15.0% growth" in line

    assert "only a speed-up brings" in line

    # Far outside the range: likelier another measure than another pace.
    sold = compare(75)
    assert sold.pace is None and sold.reported_growth == pytest.approx(0.25)
    assert "No verdict" in describe(sold)[0]
    adjusted = compare(63, _figure("eps_current_year", eps_basis="adjusted"))
    assert adjusted.needed_growth is None
    assert "adjusted EPS" in adjusted.pace_unavailable_reason
    assert (
        "leaves out one-off items"
        in describe(adjusted, _figure("eps_current_year", eps_basis="adjusted"))[0]
    )


def test_adjusted_eps_is_compared_through_the_analysts_own_figures(prepared_data):  # noqa: F811
    def estimate(period: str, average: float, year_ago: float) -> AnalystEstimate:
        return AnalystEstimate(
            period=period,
            metric="eps",
            average=average,
            low=average * 0.98,
            high=average * 1.02,
            analysts=9,
            year_ago=year_ago,
        )

    financials = _year_to_date(63, 60)
    nine_months = [
        item.model_copy(update={"period_end": date(item.period_end.year, 9, 30)})
        for item in financials.year_to_date
    ]
    expectations = SimpleNamespace(
        estimates=[
            estimate("current_year", 20.0, 17.0),
            estimate("current_quarter", 5.0, 4.8),
        ]
    )
    figure = _figure("eps_current_year", eps_basis="adjusted")

    def compare(year_to_date):
        prepared = prepared_data.model_copy(
            update={
                "financials": financials.model_copy(
                    update={"year_to_date": year_to_date}
                ),
                "expectations": expectations,
            }
        )
        return compare_items(prepared, [figure], [], guidance_tolerance=0.02)[
            figure.item
        ]

    result = compare(nine_months)
    assert result.method == "implied_by_estimates"
    assert result.reported_growth == pytest.approx(15.0 / 12.2 - 1)
    assert result.needed_growth == pytest.approx(5.0 / 4.8 - 1)
    assert result.pace == "ahead"
    # A sold business makes the analysts' full year and quarter cover different things.
    financials = financials.model_copy(update={"restated_metrics": ["revenue"]})
    assert compare(nine_months).pace is None
    financials = financials.model_copy(update={"restated_metrics": []})
    # With two quarters open, the current one is not all that is left.
    assert compare(financials.year_to_date).pace is None


def _finalize(draft: dict[str, Any], figure=None, comparison=None, signals=()):
    return finalize_stance(
        StanceDraft.model_validate(draft),
        figure or _figure(),
        StanceComparison(**(comparison or {})),
        [_signal(s) if s is None or isinstance(s, str) else s for s in signals],
        ConsensusFreshness(label="priced_in", explanation="Priced in."),
        policy=StancePolicy(min_analysts=3, guidance_tolerance=0.02),
        sourced_ids={"filing"},
        next_earnings=None,
        problem=lambda claim: None,
    )


def _signal(reading: str | None) -> ConsensusSignal:
    return ConsensusSignal(
        name="growth_trend", reading=reading, text="Computed.", evidence_ids=["filing"]
    )


@pytest.mark.parametrize(
    ("stance", "signals", "limit"),
    [
        ("above", ["above", "above"], "high"),
        ("above", ["above", "above", "in_line"], "high"),
        ("above", ["above", None], "medium"),
        ("above", ["above", "below"], "low"),
        ("above", ["below"], "low"),
        ("above", [], "low"),
        ("in_line", ["in_line"], "medium"),
        ("in_line", ["in_line", "above"], "low"),
    ],
)
def test_signals_cap_confidence_and_never_change_the_stance(stance, signals, limit):
    assert confidence_limit(stance, [_signal(s) for s in signals]) == limit
    draft = _stance(stance, "filing", confidence="high")
    result, _ = _finalize(draft, signals=signals)
    assert (result.stance, result.confidence) == (stance, limit)
    modest, _ = _finalize(draft | {"confidence": "low"}, signals=signals)
    assert modest.confidence == "low"


def test_a_stance_needs_support_on_its_own_side():
    against = _stance("below", "filing") | {"stance": "above"}
    result, _ = _finalize(against)
    assert (result.stance, result.confidence) == ("unclear", None)
    assert "is on its side" in result.check.notes[0]
    # A computed signal is support enough.
    assert _finalize(against, signals=["above"])[0].confidence == "medium"
    guided, _ = _finalize(
        _stance("above", "filing"),
        comparison={"guidance_reading": "below", "guidance_vs_consensus": -0.05},
    )
    assert "contradicts 'above'" in guided.check.notes[0]


def test_a_guess_is_never_heavy_and_our_own_view_is_no_fact():
    draft = _stance(
        "above",
        "filing",
        case_above=[
            _point("Our view on revenue: above the consensus.", "filing"),
            _point("Demand could grow.", "filing", weight="heavy"),
        ],
    )
    result, notes = _finalize(draft, signals=["above"])
    [point] = result.case_above
    assert (point.kind, point.weight) == ("inference", "light")
    assert "own view" in notes[0]


def test_a_point_that_repeats_a_computed_signal_is_dropped():
    signal = _signal("above").model_copy(
        update={"text": "Revenue grew +18.0% so far and +20.9% in the latest quarter."}
    )
    draft = _stance(
        "above",
        "filing",
        case_above=[
            _point("Revenue grew +20.9% in the latest quarter.", "filing"),
            _point("A new plant opened in May 2026.", "filing"),
        ],
    )
    result, notes = _finalize(draft, signals=[signal])
    assert [p.claim.text for p in result.case_above] == [
        "A new plant opened in May 2026."
    ]
    assert "repeats a computed signal" in notes[0]


def test_next_year_signals_compare_growth_margins_and_revisions(prepared_data):  # noqa: F811
    revenue = _figure("revenue_next_year", fiscal_year=2027, growth=0.05)
    eps = _figure("eps_next_year", fiscal_year=2027, growth=0.2)

    def signals(revenue=revenue, up=9, down=1, quarters=None):
        financials = _year_to_date(66, 60)
        if quarters:
            financials = financials.model_copy(update={"quarterly": quarters})
        prepared = prepared_data.model_copy(
            update={
                "financials": financials,
                "expectations": SimpleNamespace(
                    estimates=[],
                    revisions=[
                        SimpleNamespace(
                            period="next_year", up_30_days=up, down_30_days=down
                        )
                    ],
                ),
            }
        )
        built = build_signals(prepared, [revenue, eps], {}, SIGNALS)
        return {s.name: s for found in built.values() for s in found}

    # 66 against 60 so far, 33 against 30 in the quarter: 10% both times.
    found = signals()
    assert found["growth_trend"].reading == "above"
    assert "growth is steady" in found["growth_trend"].text
    assert "+10.0% in the first 6 months" in found["growth_trend"].text
    assert found["estimate_revisions"].reading == "above"
    # EPS must outgrow sales and the margin rose from 20% to 27.3%.
    assert found["margin_support"].reading == "in_line"
    assert "faster than sales" in found["margin_support"].text

    def trend(growth: float):
        figure = revenue.model_copy(update={"growth": growth})
        return signals(figure)["growth_trend"].reading

    assert (trend(0.105), trend(0.2), trend(-0.2)) == ("in_line", "below", None)
    assert signals(up=5, down=4)["estimate_revisions"].reading is None
    assert "estimate_revisions" not in signals(up=2, down=1)
    thinner = [
        _fact("revenue", "2026-06-30", 33, quarter=True),
        _fact("revenue", "2025-06-30", 30, quarter=True),
        _fact("operating_income", "2026-06-30", 5, quarter=True),
        _fact("operating_income", "2025-06-30", 6, quarter=True),
    ]
    assert signals(quarters=thinner)["margin_support"].reading == "below"


@pytest.mark.parametrize(
    ("signal", "direction", "kept"),
    [
        ("Payment volumes fall in the fourth quarter.", "below", True),
        ("Payment volumes rise in the fourth quarter.", "above", False),
        ("A restructuring charge is recorded.", "below", False),
    ],
)
def test_a_signal_must_be_able_to_prove_the_stance_wrong(signal, direction, kept):
    draft = _stance(
        "above",
        "filing",
        would_change_if={
            "signal": signal,
            "direction_if_seen": direction,
            "form": "10-K",
            "item": None,
        },
    )
    result, _ = _finalize(draft, _figure("eps_current_year", eps_basis="adjusted"))
    assert (result.would_change_if is not None) is kept


@pytest.mark.parametrize(
    ("basis", "stance"), [("adjusted", "unclear"), ("gaap", "below")]
)
def test_a_one_off_charge_says_nothing_about_adjusted_eps(basis, stance):
    charge = _point("It recorded charges of $156 million.", "filing")
    result, notes = _finalize(
        _stance("below", "filing", case_below=[charge]),
        _figure("eps_current_year", eps_basis=basis),
    )
    assert result.stance == stance
    assert any("one-off item" in n for n in notes) == (basis == "adjusted")


def test_metrics_are_worded_by_code():
    def metric(name: str, value: float, **extra: Any) -> PositionMetric:
        return PositionMetric(
            metric=name, value=value, unit="ratio", evidence_ids=["x"], **extra
        )

    assert "cut their estimates" in describe_metric(
        metric("eps_revision_balance_30_days", -0.48)
    )
    assert describe_metric(metric("position_in_52_week_range", 0.104)) == (
        "The share price is 10% of the way up from its 52-week low to its 52-week high."
    )
    assert "quarter ended 2026-09-30" in describe_metric(
        metric(
            "quarter_revenue_growth_year_over_year",
            0.14,
            period_end=date(2026, 9, 30),
        )
    )


def test_assembly_keeps_only_cited_sources_and_rejects_unknown_ids(
    thesis_payload,  # noqa: F811
    prepared_data,  # noqa: F811
):
    thesis = StockAssetThesis.model_validate(thesis_payload)
    unused = thesis.sources_and_evidence[0].model_copy(
        update={"evidence_id": "filing-unused"}
    )
    sections = {
        "asset": "EXAMPLE",
        "as_of": AS_OF,
        "prepared": prepared_data,
        "current_position": thesis.current_position,
        "short_thesis_overview": thesis.short_thesis_overview,
        "asset_overview": thesis.asset_overview,
        "market_expectations": thesis.market_expectations,
        "catalysts": [],
        "risks": thesis.thesis_risks_and_invalidation,
    }

    assembled = assemble_thesis(
        **sections, evidence=[*thesis.sources_and_evidence, unused]
    )

    assert assembled.company_name == "Example Corp"
    assert assembled.cik == "0000000123"
    assert assembled.researched_at == AS_OF
    assert [s.evidence_id for s in assembled.sources_and_evidence] == [
        "filing-2025-business",
        "fact-2025-revenue",
        "estimates-example",
        "quote-example",
    ]
    with pytest.raises(ServiceError, match="assembly failed validation"):
        assemble_thesis(**sections, evidence=thesis.sources_and_evidence[:1])


async def test_parent_graph_runs_position_synthesis_and_assembly(
    thesis_payload,  # noqa: F811
    prepared_data,  # noqa: F811
):
    thesis = StockAssetThesis.model_validate(thesis_payload)
    preparation, overview, catalysts, risks = analysis_mocks(prepared_data, thesis)
    unused = thesis.sources_and_evidence[0].model_copy(
        update={"evidence_id": "filing-unused"}
    )
    preparation.ainvoke.return_value = {
        "prepared_data": prepared_data,
        "evidence": [*thesis.sources_and_evidence, unused],
    }
    claim = {"text": "Plain summary.", "evidence_ids": []}
    point = _point("Plain point.")
    model = _Model(
        _stance("above", "E1", case_above=[point], case_below=[point]),
        {
            "investment_thesis": _thesis_draft(claim),
            "business_health_summary": claim,
            "expectations_summary": claim,
            "recent_changes_summary": claim,
            "price_context_summary": claim,
        },
    )

    class ExpectationsGraph(AssetThesisGraph):
        async def market_expectations(self, state):
            return {"consensus": thesis.market_expectations.consensus, "guidance": []}

    graph = ExpectationsGraph(
        data_preparation=preparation,
        asset_overview=overview,
        catalysts=catalysts,
        risks=risks,
        synthesis=_service(model),
        freshness_policy=FreshnessPolicy(
            lookback_days=30, min_reaction=2.0, caught_up_share=0.5, volatility_days=60
        ),
    )
    result = await AssetThesisGraphRunner(graph).run_result(
        AssetThesisRequest(asset="EXAMPLE", asset_type="stock")
    )

    final = result.thesis
    market = final.market_expectations
    assert market.consensus == thesis.market_expectations.consensus
    assert market.freshness.label == "no_recent_events"
    assert "No market expectations data is available." in market.limitations
    [stance] = final.short_thesis_overview.stances
    assert stance.item == "revenue_next_year" and stance.stance == "unclear"
    assert final.current_position.business_health.summary.text == "Plain summary."
    assert final.current_position.business_health.metrics[0].unavailable_reason
    assert "filing-unused" not in {s.evidence_id for s in final.sources_and_evidence}
    assert result.corpus_id == "corpus-1"
    assert result.dropped_claims[0] == "risks: dropped one"
    # No point of the investment thesis had a source: the overview's idea stands in.
    # The other two are the stance's own points.
    assert sum("cites no source" in note for note in result.dropped_claims) == 6


@pytest.fixture
async def database(tmp_path: Path):
    database = Database(tmp_path / "spider-ai.db")
    await database.initialize()
    yield database
    await database.close()


def _run_metadata() -> dict[str, Any]:
    return {
        "research_id": "research-1",
        "as_of": AS_OF,
        "corpus_id": "corpus-1",
        "dropped_claims": ["risks: dropped one"],
    }


async def test_persistence_saves_thesis_with_run_metadata(
    database,
    thesis_payload,  # noqa: F811
):
    service = ThesisArtifactPersistenceService(
        database,
        model="qwen3:14b",
        prompt_versions={"synthesis": "thesis-synthesis-v1"},
        valuation_policy_version="policy-v1",
    )
    thesis = StockAssetThesis.model_validate(thesis_payload)

    artifact_id = await service.persist(thesis, **_run_metadata())

    async with database.session_factory() as session:
        record = await ThesisResearchArtifactDao(session).get_by_research_id(
            "research-1"
        )
    assert record is not None
    assert record.research_artifact_id == artifact_id
    assert record.thesis == thesis
    assert record.corpus_id == "corpus-1"
    assert record.model == "qwen3:14b"
    assert record.prompt_versions == {"synthesis": "thesis-synthesis-v1"}
    assert record.valuation_policy_version == "policy-v1"
    assert record.dropped_claims == ["risks: dropped one"]
    assert record.data_as_of.replace(tzinfo=UTC) == AS_OF
    with pytest.raises(Exception):  # research_id is unique
        await service.persist(thesis, **_run_metadata())


async def test_graph_persists_the_assembled_thesis_and_maps_save_failures(
    thesis_payload,  # noqa: F811
    prepared_data,  # noqa: F811
):
    thesis = StockAssetThesis.model_validate(thesis_payload)
    persistence = AsyncMock(spec=ThesisArtifactPersistenceService)
    persistence.persist.return_value = 11
    graph = AssetThesisGraph(persistence=persistence)
    state = {
        "asset": "EXAMPLE",
        "prepared_data": prepared_data,
        "final_response": thesis,
        **_run_metadata(),
    }

    assert await graph.persist_thesis(state) == {"research_artifact_id": 11}
    persistence.persist.assert_awaited_once_with(thesis, **_run_metadata())

    persistence.persist.side_effect = RuntimeError("disk full")
    with pytest.raises(ServiceError, match="persistence failed"):
        await graph.persist_thesis(state)
    assert await AssetThesisGraph().persist_thesis(state) == {
        "research_artifact_id": None
    }


def test_reported_eps_above_the_highest_estimate_means_analysts_left_a_gain_out(
    prepared_data,  # noqa: F811
):
    from app.workflows.asset_thesis.consensus.figures import _leaves_out_one_off

    def check(reported: float) -> bool:
        item = _fact("revenue", "2026-09-30", reported).model_copy(
            update={"metric": "eps_diluted", "unit": "USD_per_share"}
        )
        financials = _financials().model_copy(update={"year_to_date": [item]})
        estimate = AnalystEstimate(
            period="current_year",
            metric="eps",
            average=4.2,
            low=3.6,
            high=4.8,
            analysts=20,
            year_ago=1.4,
        )
        return _leaves_out_one_off(
            prepared_data.model_copy(update={"financials": financials}), estimate
        )

    assert check(7.36)
    assert not check(3.1)


def test_an_announcement_date_is_not_the_date_of_the_event():
    from app.workflows.asset_thesis.catalysts.graph import _without_announcement_date

    filed = date(2026, 10, 28)
    text, cut = _without_announcement_date(
        "The CFO will depart from the role on October 28, 2026, and advise to July.",
        filed,
    )
    assert text == "The CFO will depart from the role, and advise to July."
    assert cut == [filed]
    later = "On October 28, 2026 it announced the CFO will leave on March 1, 2027."
    assert _without_announcement_date(later, filed) == (later, [])


def test_net_income_growth_driven_by_one_off_items_is_not_offered():
    from app.workflows.asset_thesis.overview.facts import build_facts_block

    def net_income_line(value: float) -> str:
        financials = _financials()
        quarterly = [
            i.model_copy(update={"value": value})
            if i.metric == "net_income" and i.period_end.year == 2026
            else i
            for i in financials.quarterly
        ]
        evidence = [
            SimpleNamespace(evidence_id=e)
            for i in [*financials.annual, *quarterly]
            for e in i.evidence_ids
        ]
        block = build_facts_block(
            SimpleNamespace(
                annual=financials.annual,
                quarterly=quarterly,
                fiscal_year_ends=financials.fiscal_year_ends,
                evidence=evidence,
            )
        )
        return next(
            line
            for line in block.text.splitlines()
            if "net_income" in line and "quarter ended" in line
        )

    assert "20.0%" in net_income_line(6)
    assert "outside operations" in net_income_line(60)


def test_costs_are_not_argued_as_moving_revenue():
    from app.workflows.asset_thesis.synthesis.inputs import _only_a_cost

    accrual = "It accrued liabilities of $1.0 billion for the patent case."
    assert _only_a_cost("revenue_next_year", accrual)
    assert not _only_a_cost("eps_next_year", accrual)
    assert not _only_a_cost("revenue_next_year", "Export controls limit sales.")
