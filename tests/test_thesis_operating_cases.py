"""Low/high operating cases from reported history, and the widened model range."""

from datetime import date
from typing import Any

import pytest

from app.agents.asset_thesis.valuation.assumptions import derive_base_assumptions
from app.agents.asset_thesis.valuation.operating_cases import (
    historical_operating_range,
    scenario_paths,
)
from app.market_data.sec_company_facts import HISTORY_YEARS
from tests.test_thesis_data_preparation import (
    K24,
    K25,
    K26,
    Q26,
    _company_facts,
    _row,
)
from tests.test_thesis_data_preparation import _normalize as _normalize_facts
from tests.test_thesis_overview import _prepared
from tests.test_thesis_valuation import (
    _market,
    _Model,
    _overview,
    _policy,
    _rich_financials,
    _service,
)

K22 = "a-22"
# fiscal year -> (revenue, operating income); 2023-2025 come from _company_facts.
_OLDER = {2019: (70.0, 14.0), 2020: (60.0, 6.0), 2021: (80.0, 20.0), 2022: (90.0, 27.0)}


def _with_history(payload: dict[str, Any], years=_OLDER) -> dict[str, Any]:
    """Older fiscal years reported once, in a 10-K filed in early 2023."""
    gaap = payload["facts"]["us-gaap"]
    for year, (revenue, operating_income) in years.items():
        start, end = f"{year}-01-01", f"{year}-12-31"
        gaap["SalesRevenueNet"]["units"]["USD"].append(
            _row(start, end, revenue, K22, "2023-02-01", "10-K")
        )
        gaap["OperatingIncomeLoss"]["units"]["USD"].append(
            _row(start, end, operating_income, K22, "2023-02-01", "10-K")
        )
    return payload


def _financials(years=_OLDER):
    return _normalize_facts(
        payload=_with_history(_company_facts(), years),
        available_accessions={K22, K24, K25, K26, Q26},
    )


def test_normalizer_keeps_revenue_and_margin_history_beyond_three_years():
    financials = _financials()
    assert len(financials.fiscal_year_ends) == 3
    ends = sorted({item.period_end for item in financials.history}, reverse=True)
    assert [end.year for end in ends] == [2025, 2024, 2023, 2022, 2021, 2020, 2019]
    assert len(ends) <= HISTORY_YEARS
    assert {item.metric for item in financials.history} == {
        "revenue",
        "operating_income",
    }
    assert all(item.evidence_ids for item in financials.history)
    # Facts from filings after as_of never enter the history.
    assert _normalize_facts().history[0].period_end == date(2025, 12, 31)


def test_operating_range_uses_reported_extremes_clamped_by_policy():
    history = historical_operating_range(_financials(), _policy())
    assert history is not None
    assert history.fiscal_years == 7
    assert (history.first_year.year, history.last_year.year) == (2019, 2025)
    # 2020 fell 14.3% and 2021 rose 33.3%: both are clamped to the policy band.
    assert history.low_growth == -0.05
    assert history.high_growth == 0.25
    assert history.low_margin == pytest.approx(6 / 60)
    assert history.high_margin == pytest.approx(40 / 120)
    assert history.evidence_ids

    unclamped = historical_operating_range(
        _financials(), _policy(growth_floor=-0.5, growth_cap=0.5)
    )
    assert unclamped.low_growth == pytest.approx(60 / 70 - 1)
    assert unclamped.high_growth == pytest.approx(80 / 60 - 1)


def test_operating_range_needs_an_unbroken_run_of_years():
    # 2022 missing: the newest unbroken run is 2023-2025, three years < four.
    gap = {year: v for year, v in _OLDER.items() if year != 2022}
    assert historical_operating_range(_financials(gap), _policy()) is None
    assert (
        historical_operating_range(_financials(), _policy(history_min_years=8)) is None
    )
    assert historical_operating_range(None, _policy()) is None


def test_history_paths_fade_growth_and_bracket_the_base_case():
    financials = _financials()
    policy = _policy()
    base = derive_base_assumptions(financials, policy).values
    paths = scenario_paths(base, policy, historical_operating_range(financials, policy))
    growth, margin = paths["revenue_growth"], paths["operating_margin"]
    assert growth["low"][0] == -0.05 and growth["high"][0] == 0.25
    # Growth fades to terminal growth like the base case.
    assert growth["high"][4] == pytest.approx(0.25 + (0.025 - 0.25) * 0.8)
    for year in range(5):
        assert growth["low"][year] <= growth["base"][year] <= growth["high"][year]
        assert margin["low"][year] <= margin["base"][year] <= margin["high"][year]
    assert margin["high"] == [pytest.approx(1 / 3)] * 5
    # Other assumptions keep the policy deltas.
    assert paths["tax_rate"]["high"][0] == pytest.approx(
        base.forecast_years[0].tax_rate + 0.02
    )

    fallback = scenario_paths(base, policy, None)
    assert fallback["revenue_growth"]["high"][0] == pytest.approx(
        base.forecast_years[0].revenue_growth + 0.02
    )


async def test_service_widens_the_model_range_with_history_cases():
    rich, extended = _rich_financials(), _financials()
    evidence = {e.evidence_id: e for e in [*rich.evidence, *extended.evidence]}
    financials = rich.model_copy(
        update={"history": extended.history, "evidence": list(evidence.values())}
    )
    prepared = _prepared().model_copy(
        update={"financials": financials, "market_data": _market()}
    )
    outcome = await _service(_Model({"choices": []})).value(prepared, _overview())
    valuation = outcome.valuation
    cases = {case.case: case for case in valuation.operating_cases}
    assert cases["low"].basis == "company_history" == cases["high"].basis
    assert cases["low"].first_year_revenue_growth == -0.05
    assert cases["high"].operating_margin == pytest.approx(1 / 3)
    assert cases["low"].history_first_fiscal_year_end == date(2019, 12, 31)
    assert cases["low"].evidence_ids

    by_case: dict[str, list[float]] = {}
    for point in valuation.sensitivity:
        by_case.setdefault(point.operating_case, []).append(
            point.intrinsic_value_per_share.value
        )
    assert len(valuation.sensitivity) == 27
    assert min(by_case["low"]) < min(by_case["base"])
    assert max(by_case["high"]) > max(by_case["base"])
    assert any("2019 to 2025" in claim.text for claim in valuation.limitations)
