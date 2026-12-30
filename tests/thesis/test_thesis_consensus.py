"""T2 market expectations: consensus figures, freshness, guidance, signals."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from app.domain.schemas.asset_thesis import (
    ConsensusFigure,
    MarketExpectationsEvidence,
    MarketPriceEvidence,
    ThesisCatalyst,
)
from app.domain.schemas.market_expectations import (
    AnalystEstimate,
    AnalystTargetAction,
    RevenuePath,
    RevenuePoint,
    TargetSummary,
)
from app.domain.schemas.thesis_data import (
    MarketQuote,
    PreparedExpectations,
    PreparedMarketData,
    PriceBar,
)
from app.filings.schemas import FilingEvidenceBundle, FilingRetrievalRequest
from app.workflows.asset_thesis.consensus.figures import (
    build_market_expectations,
    consensus_figures,
)
from app.workflows.asset_thesis.consensus.freshness import (
    SCHEDULED_EARNINGS_TITLE,
    FreshnessPolicy,
    consensus_freshness,
)
from app.workflows.asset_thesis.consensus.guidance import ThesisGuidanceService
from app.workflows.asset_thesis.consensus.stances import SignalDraft
from app.workflows.asset_thesis.prompts.guidance import (
    ThesisGuidancePromptBuilder,
)
from app.workflows.asset_thesis.section_retrieval import SectionRetriever
from app.workflows.asset_thesis.state import PreparedThesisData
from tests.thesis.test_thesis_overview import (
    POLICY,
    _bundle,
    _excerpt,
    _Metadata,
    _Model,
    _prepared,
    _Retrieval,
)
from tests.thesis.test_thesis_plumbing import _packer

AS_OF = datetime(2026, 9, 27, 21, tzinfo=UTC)  # 17:00 ET
ESTIMATES_ID = "expectations:fake:EXM:analyst_estimates"
FRESHNESS = FreshnessPolicy(
    lookback_days=30, min_reaction=2.0, caught_up_share=0.5, volatility_days=60
)


def _evidence(view: str = "analyst_estimates") -> MarketExpectationsEvidence:
    return MarketExpectationsEvidence(
        evidence_id=f"expectations:fake:EXM:{view}",
        url="https://example.test/expectations",
        retrieved_at=AS_OF,
        provider="fake",
        view=view,
        observed_at=AS_OF,
    )


def _estimate(metric: str, period: str, average: float, **extra: Any):
    return AnalystEstimate(
        period=period,
        metric=metric,
        average=average,
        low=average * 0.9,
        high=average * 1.1,
        analysts=extra.pop("analysts", 12),
        **extra,
    )


def _path(*, reported: bool = True) -> RevenuePath:
    points = [
        RevenuePoint(fiscal_year=2025, source="reported", revenue=100.0, growth=0.1)
    ]
    points = points if reported else []
    points += [
        RevenuePoint(
            fiscal_year=year,
            source="consensus",
            revenue=revenue,
            low=revenue * 0.95,
            high=revenue * 1.05,
            analysts=11,
            growth=growth,
            evidence_ids=[ESTIMATES_ID],
        )
        for year, revenue, growth in ((2026, 110.0, 0.1), (2027, 121.0, 0.1))
    ]
    return RevenuePath(basis="matched" if reported else "consensus_only", points=points)


def _targets(updated: int, firms: int = 4) -> TargetSummary:
    """``updated`` of ``firms`` published after the event window opened."""
    actions = [
        AnalystTargetAction(
            firm=f"Firm {index}",
            announced_at=AS_OF - timedelta(days=2 if index < updated else 90),
            price_target=120.0,
        )
        for index in range(firms)
    ]
    return TargetSummary(
        firms=firms,
        window_days=365,
        low=110,
        high=130,
        median=120,
        latest_by_firm=actions,
    )


def _expectations(**changes: Any) -> PreparedExpectations:
    values: dict[str, Any] = {
        "provider": "fake",
        "observed_at": AS_OF,
        "reference_price": 100.0,
        "targets": _targets(updated=0),
        "estimates": [
            _estimate("eps", "current_year", 5.5, year_ago=5.0),
            _estimate("eps", "next_year", 6.05, analysts=2),
            _estimate("revenue", "current_year", 110.0, year_ago=100.0),
        ],
        "revisions": [],
        "ratings": None,
        "revenue_path": _path(),
        "implied_move": None,
        "straddles": [],
        "short_interest": None,
        "past_earnings_moves": [],
        "readings": [],
        "evidence": [_evidence(), _evidence("analyst_targets")],
        "gaps": ["No options quotes."],
    }
    return PreparedExpectations(**(values | changes))


def _history(after_event: float, *, event: date) -> list[PriceBar]:
    """Alternating +/-1% days before the event, then a flat level after it."""
    bars = []
    day = date(2026, 6, 1)
    index = 0
    while day <= AS_OF.date():
        close = after_event if day >= event else (101.0 if index % 2 else 99.0)
        bars.append(PriceBar(day=day, close=close, dividend=0.0))
        day += timedelta(days=1)
        index += 1
    return bars


def _prepared_with(
    *, after_event: float = 100.0, event: date = date(2026, 9, 22), **expectations
) -> PreparedThesisData:
    history_evidence = MarketPriceEvidence(
        evidence_id="price:fake:EXM:history",
        url="https://example.test/history",
        retrieved_at=AS_OF,
        provider="fake",
        price_as_of=AS_OF,
    )
    flat = [
        PriceBar(day=bar.day, close=400.0, dividend=0.0)
        for bar in _history(1.0, event=event)
    ]
    market = PreparedMarketData(
        provider="fake",
        quote=MarketQuote(
            price=after_event,
            price_as_of=AS_OF,
            basis="daily_close",
            evidence=history_evidence.model_copy(
                update={"evidence_id": "price:fake:EXM:quote"}
            ),
        ),
        daily_history=_history(after_event, event=event),
        history_evidence=history_evidence,
        benchmark_symbol="SPY",
        benchmark_history=flat,
    )
    return _prepared().model_copy(
        update={"market_data": market, "expectations": _expectations(**expectations)}
    )


def _catalyst(
    title: str = "Contract loss",
    direction: str = "negative",
    disclosed_on: date = date(2026, 9, 22),
    materiality: str = "undetermined",
) -> ThesisCatalyst:
    return ThesisCatalyst.model_validate(
        {
            "title": title,
            "disclosed_event": "The largest customer did not renew.",
            "disclosed_on": disclosed_on,
            "status": "realized",
            "direction": direction,
            "potential_business_impact": "Lowers next year's revenue.",
            "exposure": {
                "affected_business_line": None,
                "materiality": materiality,
                "basis": "Contract value is not disclosed.",
                "undisclosed": ["Contract value"],
                "evidence_ids": ["sec-chunk:e1"]
                if materiality != "undetermined"
                else [],
            },
            "linked_items": ["revenue_next_year"],
            "horizon": "Next fiscal year.",
            "evidence_ids": ["sec-chunk:e1"],
        }
    )


def test_consensus_figures_sit_on_the_reported_fiscal_calendar():
    figures = consensus_figures(_prepared_with())

    assert [(f.item, f.fiscal_year) for f in figures] == [
        ("revenue_current_year", 2026),
        ("revenue_next_year", 2027),
        ("eps_current_year", 2026),
        ("eps_next_year", 2027),
    ]
    revenue, _, eps_now, eps_next = figures
    assert (revenue.average, revenue.analysts, revenue.growth) == (110.0, 11, 0.1)
    assert revenue.evidence_ids == [ESTIMATES_ID]
    # EPS growth uses one source: the provider's own year-ago and current year.
    assert eps_now.growth == pytest.approx(0.1)
    assert eps_next.growth == pytest.approx(0.1)
    assert eps_next.analysts == 2 and eps_next.evidence_ids == [ESTIMATES_ID]


def test_without_a_reported_year_there_is_no_calendar_and_no_figure():
    prepared = _prepared_with(revenue_path=_path(reported=False))
    assert consensus_figures(prepared) == []
    section = build_market_expectations(
        prepared,
        [],
        [],
        consensus_freshness(prepared, [], AS_OF, FRESHNESS),
    )
    assert section.consensus == []
    assert section.limitations == [
        "No options quotes.",
        "No analyst consensus could be placed on a reported fiscal year, so the "
        "thesis takes no stance against consensus.",
    ]
    assert section.reference_price.value == 100.0
    assert section.evidence_ids == ["expectations:fake:EXM:analyst_targets"]


def test_freshness_without_recent_material_events():
    prepared = _prepared_with()
    old = _catalyst(disclosed_on=date(2026, 7, 1))
    small = _catalyst(title="Small deal", materiality="immaterial")
    scheduled = _catalyst(title=SCHEDULED_EARNINGS_TITLE)
    freshness = consensus_freshness(prepared, [old, small, scheduled], AS_OF, FRESHNESS)
    assert freshness.label == "no_recent_events"


@pytest.mark.parametrize(
    "after_event, updated, label",
    [
        (110.0, 3, "priced_in"),  # big move, 3 of 4 firms updated
        (110.0, 1, "catching_up"),  # big move, 1 of 4 firms updated
        (100.0, 0, "no_reaction"),  # price within its normal range
    ],
)
def test_freshness_compares_the_reaction_with_target_updates(
    after_event, updated, label
):
    prepared = _prepared_with(after_event=after_event, targets=_targets(updated))
    freshness = consensus_freshness(prepared, [_catalyst()], AS_OF, FRESHNESS)

    assert freshness.label == label
    assert freshness.window_start == date(2026, 9, 22)
    assert freshness.events == ["Contract loss"]
    assert freshness.firms_updated_share == updated / 4
    assert freshness.evidence_ids == ["price:fake:EXM:history"]
    if label != "no_reaction":
        # About +10% against a flat benchmark, over six days of ~1% moves.
        assert freshness.abnormal_move == pytest.approx(0.1, abs=0.02)
        assert freshness.reaction > FRESHNESS.min_reaction


def test_freshness_flags_mixed_events_and_missing_history():
    prepared = _prepared_with()
    events = [
        _catalyst(),
        _catalyst(title="New product launch", direction="positive"),
    ]
    assert consensus_freshness(prepared, events, AS_OF, FRESHNESS).label == "mixed"

    short = prepared.model_copy(
        update={
            "market_data": prepared.market_data.model_copy(
                update={"daily_history": prepared.market_data.daily_history[-10:]}
            )
        }
    )
    unknown = consensus_freshness(short, events, AS_OF, FRESHNESS)
    assert unknown.label == "unknown" and unknown.reaction is None


def test_freshness_policy_rejects_inconsistent_settings():
    with pytest.raises(ValueError):
        FreshnessPolicy(
            lookback_days=0, min_reaction=2.0, caught_up_share=0.5, volatility_days=60
        )
    with pytest.raises(ValueError):
        FreshnessPolicy(
            lookback_days=30, min_reaction=2.0, caught_up_share=1.5, volatility_days=60
        )


def test_only_a_results_report_gets_the_earnings_date():
    results = SignalDraft(
        signal="Revenue misses.", direction_if_seen="below", form="8-K", item="2.02"
    ).finalize(date(2026, 10, 30))
    assert results.where.expected_by == date(2026, 10, 30)
    other = SignalDraft(
        signal="A cyber incident.", direction_if_seen="below", form="8-K", item="1.05"
    ).finalize(date(2026, 10, 30))
    assert other.where.expected_by is None
    quarterly = SignalDraft(
        signal="Revenue slows.", direction_if_seen="below", form="10-Q", item="2.02"
    ).finalize(date(2026, 10, 30))
    assert (quarterly.where.item, quarterly.where.expected_by) == (None, None)
    annual = SignalDraft(
        signal="Segment margin falls.", direction_if_seen=None, form="10-K", item=None
    ).finalize(None)
    assert (annual.where.form, annual.where.expected_by) == ("10-K", None)


class _GuidanceRetrieval(_Retrieval):
    async def retrieve(self, request: FilingRetrievalRequest) -> FilingEvidenceBundle:
        self.questions.append(request.question)
        return _bundle(
            request.question,
            [
                _excerpt(
                    1,
                    "chunk-guidance",
                    "For fiscal 2026 we expect net revenue of $106 million to "
                    "$110 million and revenue growth of 6% to 8%. EPS of $5.20.",
                )
            ],
        )


def _guidance_item(**changes: Any) -> dict[str, Any]:
    values = {
        "metric": "revenue",
        "statement": "Net revenue of $106 million to $110 million.",
        "period": "fiscal 2026",
        "period_type": "fiscal_year",
        "fiscal_year": 2026,
        "low": 106,
        "high": 110,
        "scale": "millions",
        "unit": "USD",
        "evidence_ids": ["E1"],
    }
    return values | changes


async def test_guidance_keeps_printed_numbers_and_compares_with_consensus():
    figure = ConsensusFigure(
        item="revenue_current_year",
        fiscal_year=2026,
        unit="USD",
        average=110e6,
        low=100e6,
        high=120e6,
        analysts=11,
        growth=0.1,
        evidence_ids=[ESTIMATES_ID],
    )
    payload = {
        "items": [
            _guidance_item(),
            _guidance_item(
                statement="Revenue growth of 6% to 8%.",
                low=6,
                high=8,
                scale=None,
                unit="growth_rate",
            ),
            _guidance_item(
                metric="eps",
                statement="EPS of about $5.40.",
                low=5.4,
                high=5.4,
                scale=None,
                unit="USD_per_share",
            ),
            _guidance_item(statement="Invented.", evidence_ids=["E9"]),
            _guidance_item(statement="Net revenue was $110 million, up 8%."),
            _guidance_item(period="fiscal 2025", fiscal_year=2025),
        ]
    }
    # An unknown label (E9) earns one retry; the model repeats itself.
    model = _Model(payload, payload)
    retrieval = _GuidanceRetrieval()
    service = ThesisGuidanceService(
        SectionRetriever(retrieval, _Metadata(), top_k=2),  # type: ignore[arg-type]
        _packer(window=20000),
        ThesisGuidancePromptBuilder(),
        model,  # type: ignore[arg-type]
        policy=POLICY,
    )
    outcome = await service.extract(
        asset="EXM",
        research_id="r1",
        as_of=AS_OF,
        prepared=_prepared(),
        figures=[figure],
    )

    assert retrieval.questions == list(ThesisGuidancePromptBuilder.questions)
    usd, growth, eps = outcome.items
    assert (usd.low, usd.high) == (106e6, 110e6)
    assert usd.vs_consensus == pytest.approx(108 / 110 - 1)
    assert (growth.low, growth.high) == (0.06, 0.08)
    assert growth.vs_consensus == pytest.approx(1.07 / 1.1 - 1)
    # 5.40 is not printed in the excerpt: the number is cleared, the text stays.
    assert (eps.low, eps.high, eps.unit, eps.vs_consensus) == (None, None, None, None)
    assert [record.evidence_id for record in outcome.evidence] == usd.evidence_ids
    notes = outcome.notes
    assert any("cleared numbers of 'fiscal 2026'" in note for note in notes)
    assert any("citation retry" in note or "E9" in note for note in notes)
    # Dropped: the item citing only E9, a past result, and a year already reported.
    assert len(outcome.items) == 3
    assert sum("already reported" in note for note in notes) == 2


async def test_guidance_without_a_corpus_makes_no_call():
    model = _Model()
    service = ThesisGuidanceService(
        SectionRetriever(_Retrieval(), _Metadata(), top_k=2),  # type: ignore[arg-type]
        _packer(window=20000),
        ThesisGuidancePromptBuilder(),
        model,  # type: ignore[arg-type]
        policy=POLICY,
    )
    outcome = await service.extract(
        asset="EXM",
        research_id="r1",
        as_of=AS_OF,
        prepared=_prepared(corpus=False),
        figures=[],
    )
    assert outcome.items == [] and model.prompts == []
    assert outcome.notes == ["guidance: no filing corpus"]
