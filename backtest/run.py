"""Run the production valuation for every company and date of a dataset.

    python -m backtest.run --dataset smoke [--fetch] [--store data/backtest]

``--fetch`` freezes any missing source files first (SEC and yfinance); without
it the run reads only frozen files. Writes one JSON row per case to
``<store>/runs/`` and prints a short table. No language model is called: the
valuation runs its base case, with no scenario choices.
"""

import argparse
import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from app.agents.asset_thesis.valuation import ValuationPolicy, compute_valuation
from app.api.dependencies import get_sec_client, get_thesis_valuation_policy
from app.market_data.yfinance_provider import YFinanceMarketHistoryProvider
from backtest.point_in_time import BacktestCase, build_case
from backtest.sources import SourceStore

DATASETS = Path(__file__).parent / "datasets"


@dataclass(frozen=True)
class Company:
    ticker: str
    cik: str


@dataclass(frozen=True)
class Dataset:
    name: str
    companies: list[Company]
    as_of_dates: list[date]


def load_dataset(name: str) -> Dataset:
    raw = json.loads((DATASETS / f"{name}.json").read_text())
    return Dataset(
        name=raw["name"],
        companies=[Company(**company) for company in raw["companies"]],
        as_of_dates=[date.fromisoformat(day) for day in raw["as_of_dates"]],
    )


async def freeze_missing(dataset: Dataset, store: SourceStore) -> None:
    sec, market = get_sec_client(), YFinanceMarketHistoryProvider()
    for company in dataset.companies:
        if not store.has_issuer(company.cik):
            await store.freeze_issuer(sec, company.cik)
        if not store.has_prices(company.ticker):
            await store.freeze_prices(market, company.ticker)


def value_case(case: BacktestCase, policy: ValuationPolicy) -> dict[str, Any]:
    """One result row: the inputs that matter, the range, and the label."""
    outcome = compute_valuation(case.prepared, policy)
    valuation, prepared = outcome.valuation, case.prepared
    financials = prepared.financials
    values = [
        point.intrinsic_value_per_share.value
        for point in valuation.sensitivity
        if point.intrinsic_value_per_share.value is not None
        and point.intrinsic_value_per_share.value > 0
    ]
    base_year = (
        valuation.assumptions.values.forecast_years[0]
        if valuation.assumptions
        else None
    )
    implied = valuation.price_implied_view
    return {
        "ticker": case.ticker,
        "cik": prepared.entity.cik if prepared.entity else None,
        "as_of": case.as_of.isoformat(),
        "policy_version": policy.version,
        "eligibility": prepared.valuation_eligibility,
        "ineligibility_reason": prepared.ineligibility_reason,
        "latest_fiscal_year_end": str(financials.fiscal_year_ends[0])
        if financials and financials.fiscal_year_ends
        else None,
        "price": case.price,
        "split_factor": case.split_factor,
        "value_per_share": valuation.calculated_results.intrinsic_value_per_share.value,
        "range_low": min(values) if values else None,
        "range_high": max(values) if values else None,
        "label": outcome.conclusion,
        "base_revenue_growth_y1": base_year.revenue_growth if base_year else None,
        "base_operating_margin": base_year.operating_margin if base_year else None,
        "historical_revenue_growth": implied.historical_revenue_growth.value
        if implied
        else None,
        "price_implied_revenue_growth": implied.implied_annual_revenue_growth
        if implied
        else None,
        "operating_cases": [
            {
                "case": c.case,
                "basis": c.basis,
                "revenue_growth_y1": c.first_year_revenue_growth,
                "operating_margin": c.operating_margin,
            }
            for c in valuation.operating_cases
        ],
        "assumptions_unavailable_reason": valuation.assumptions_unavailable_reason,
        "data_gaps": prepared.data_gaps,
    }


def run(dataset: Dataset, store: SourceStore, policy: ValuationPolicy) -> list[dict]:
    rows = []
    for company in dataset.companies:
        issuer, prices = store.issuer(company.cik), store.prices(company.ticker)
        for day in dataset.as_of_dates:
            case = build_case(company.ticker, issuer, prices, day)
            rows.append(value_case(case, policy))
    return rows


def _money(value: float | None) -> str:
    return "-" if value is None else f"${value:,.2f}"


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.1%}"


def print_table(rows: list[dict]) -> None:
    print(
        "ticker  as_of       price      range                   label          "
        "implied  history"
    )
    for row in rows:
        span = f"{_money(row['range_low'])}-{_money(row['range_high'])}"
        print(
            f"{row['ticker']:<7} {row['as_of'][:10]}  {_money(row['price']):<10} "
            f"{span:<23} {row['label']:<14} "
            f"{_pct(row['price_implied_revenue_growth']):<8} "
            f"{_pct(row['historical_revenue_growth'])}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", default="smoke")
    parser.add_argument("--store", type=Path, default=Path("data/backtest"))
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()

    dataset = load_dataset(args.dataset)
    store = SourceStore(args.store / "sources")
    if args.fetch:
        asyncio.run(freeze_missing(dataset, store))
    policy = get_thesis_valuation_policy()
    rows = run(dataset, store, policy)

    out_dir = args.store / "runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = out_dir / f"{dataset.name}-{policy.version}-{stamp}.jsonl"
    out.write_text("".join(json.dumps(row) + "\n" for row in rows))
    print_table(rows)
    print(f"\n{len(rows)} cases -> {out}")


if __name__ == "__main__":
    main()
