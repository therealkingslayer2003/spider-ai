"""Phase 5: position metrics, T5 synthesis, T6 assembly, persistence, service."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.agents.asset_thesis.assembly import assemble_thesis
from app.agents.asset_thesis.graph import AssetThesisGraph
from app.agents.asset_thesis.position import compute_position_metrics
from app.agents.asset_thesis.runner import AssetThesisGraphRunner
from app.agents.asset_thesis.synthesis import ThesisSynthesisService
from app.agents.asset_thesis.synthesis.inputs import render_inputs
from app.core.exceptions import ServiceError
from app.domain.schemas.asset_thesis import (
    AssetThesisRequest,
    MarketPriceEvidence,
    StockAssetThesis,
    ThesisFinancialInput,
    ThesisValuation,
)
from app.domain.schemas.thesis_data import (
    MarketQuote,
    PreparedFinancials,
    PreparedMarketData,
    PriceBar,
)
from app.infrastructure.db.dao import ThesisResearchArtifactDao
from app.infrastructure.db.database import Database
from app.llm.prompts.thesis_synthesis_prompt_builder import (
    ThesisSynthesisPromptBuilder,
)
from app.services.thesis_artifact_persistence_service import (
    ThesisArtifactPersistenceService,
)
from tests.test_asset_thesis import (  # noqa: F401  (pytest fixtures)
    analysis_mocks,
    assumptions_payload,
    prepared_data,
    thesis_payload,
)
from tests.test_thesis_overview import POLICY, _Model

AS_OF = datetime(2026, 9, 27, 12, tzinfo=UTC)
CIK = "0000000123"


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


def _valuation(thesis_payload) -> ThesisValuation:  # noqa: F811
    payload = thesis_payload["valuation"] | {
        "sensitivity": [
            {
                "discount_rate": rate,
                "terminal_growth_rate": growth,
                "intrinsic_value_per_share": {"value": value},
            }
            for rate, growth, value in [(0.08, 0.02, 12), (0.09, 0.025, 10)]
            + [(0.10, 0.03, 8)]
        ],
        "price_implied_view": {
            "implied_annual_revenue_growth": 0.12,
            "forecast_years": 5,
            "held_constant": ["operating_margin"],
            "historical_revenue_growth": {"value": 0.06},
            "evidence_ids": ["quote-example", "fact-2025-revenue"],
        },
        "price_implied_unavailable_reason": None,
    }
    return ThesisValuation.model_validate(payload)


def _by_name(metrics) -> dict[str, Any]:
    return {metric.metric: metric for metric in metrics}


def test_position_metrics_compute_each_reading(thesis_payload, prepared_data):  # noqa: F811
    prepared = prepared_data.model_copy(
        update={"financials": _financials(), "market_data": _market()}
    )
    metrics = compute_position_metrics(prepared, _valuation(thesis_payload), AS_OF)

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

    valuation = _by_name(metrics.valuation)
    assert (
        valuation["model_range_low"].value,
        valuation["model_range_high"].value,
    ) == (
        8,
        12,
    )
    assert valuation["price_implied_revenue_growth"].value == 0.12
    assert valuation["historical_revenue_growth"].value == 0.06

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
    assert 20.0 in {round(v, 1) for v in metrics.ratio_percentages()}


def test_position_metrics_explain_missing_inputs(thesis_payload, prepared_data):  # noqa: F811
    valuation = ThesisValuation.model_validate(thesis_payload["valuation"])
    metrics = compute_position_metrics(prepared_data, valuation, AS_OF)

    for reading in ("business_health", "recent_changes", "price_context"):
        for metric in getattr(metrics, reading):
            assert metric.value is None and metric.unavailable_reason
            assert metric.evidence_ids == []
    valuation_metrics = _by_name(metrics.valuation)
    assert valuation_metrics["reference_price"].value == 10
    assert valuation_metrics["model_range_low"].value is None


def _synthesis_inputs(thesis, prepared, metrics):
    return render_inputs(
        prepared=prepared,
        overview=thesis.asset_overview,
        valuation=thesis.valuation,
        metrics=metrics,
        catalysts=thesis.current_catalysts,
        risks=thesis.thesis_risks_and_invalidation,
        evidence=thesis.sources_and_evidence,
    )


async def test_synthesis_copies_the_label_and_replaces_claims_failing_checks(
    thesis_payload,  # noqa: F811
    prepared_data,  # noqa: F811
):
    thesis = StockAssetThesis.model_validate(thesis_payload)
    valuation = _valuation(thesis_payload)
    thesis = thesis.model_copy(update={"valuation": valuation})
    prepared = prepared_data.model_copy(update={"financials": _financials()})
    metrics = compute_position_metrics(prepared, valuation, AS_OF)
    labels = {
        record.evidence_id: label
        for label, record in _synthesis_inputs(
            thesis, prepared, metrics
        ).registry._records.items()
    }
    filing = labels["filing-2025-business"]
    model = _Model(
        {
            "investment_thesis": {
                "text": "Renewals may sustain growth.",
                "evidence_ids": [filing],
            },
            "valuation_rationale": {
                "text": "The stock looks undervalued.",
                "evidence_ids": [],
            },
            "principal_limitations": [
                {"text": "Margins could reach 55%.", "evidence_ids": []},
                {"text": "Only two fiscal years are covered.", "evidence_ids": []},
            ],
            "business_health_summary": {
                "text": "Revenue grew 20.0% in the latest fiscal year.",
                "evidence_ids": [],
            },
            "valuation_summary": {
                "text": "The price is compared with the model range.",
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
        }
    )
    service = ThesisSynthesisService(
        model,  # type: ignore[arg-type]
        ThesisSynthesisPromptBuilder(),
        policy=POLICY,
    )

    outcome = await service.synthesize(
        asset="EXAMPLE",
        as_of=AS_OF,
        prepared=prepared,
        overview=thesis.asset_overview,
        valuation=valuation,
        valuation_conclusion="overvalued",
        metrics=metrics,
        catalysts=[],
        risks=thesis.thesis_risks_and_invalidation,
        evidence=thesis.sources_and_evidence,
    )

    prompt = model.prompts[0]
    assert "overvalued: the reference price is above the model range" in prompt
    assert "- revenue_growth_latest_fiscal_year (period ending 2025-12-31): 20.0%" in (
        prompt
    )
    assert prompt.index("## Data and model limitations") < prompt.index(
        "## Before you answer, check"
    )
    overview = outcome.short_thesis_overview
    assert overview.valuation_conclusion == "overvalued"
    assert overview.investment_thesis.evidence_ids == ["filing-2025-business"]
    assert overview.valuation_rationale.text.startswith(
        "Under the stated assumptions, the reference price is above the model range"
    )
    assert "$8.00 to $12.00" in overview.valuation_rationale.text
    assert [c.text for c in overview.principal_limitations] == [
        "Only two fiscal years are covered."
    ]
    position = outcome.current_position
    assert position.business_health.summary.text.startswith("Revenue grew 20.0%")
    assert position.recent_changes.summary.text.startswith("The computed figures")
    assert position.business_health.metrics == metrics.business_health
    assert len(outcome.notes) == 3
    assert any("calls the stock undervalued" in note for note in outcome.notes)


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
        "valuation": thesis.valuation,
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
    model = _Model(
        {
            "investment_thesis": claim,
            "valuation_rationale": {
                "text": "Under the stated assumptions the comparison is uncertain.",
                "evidence_ids": [],
            },
            "principal_limitations": [],
            "business_health_summary": claim,
            "valuation_summary": claim,
            "recent_changes_summary": claim,
            "price_context_summary": claim,
        }
    )

    class ValuedGraph(AssetThesisGraph):
        async def valuation(self, state):
            return {"valuation": thesis.valuation, "valuation_conclusion": "uncertain"}

    graph = ValuedGraph(
        data_preparation=preparation,
        asset_overview=overview,
        catalysts=catalysts,
        risks=risks,
        synthesis=ThesisSynthesisService(
            model,  # type: ignore[arg-type]
            ThesisSynthesisPromptBuilder(),
            policy=POLICY,
        ),
    )
    result = await AssetThesisGraphRunner(graph).run_result(
        AssetThesisRequest(asset="EXAMPLE", asset_type="stock")
    )

    final = result.thesis
    assert final.short_thesis_overview.valuation_conclusion == "uncertain"
    assert final.current_position.business_health.summary.text == "Plain summary."
    assert final.current_position.business_health.metrics[0].unavailable_reason
    assert "filing-unused" not in {s.evidence_id for s in final.sources_and_evidence}
    assert result.corpus_id == "corpus-1"
    assert result.dropped_claims == ["risks: dropped one"]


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
