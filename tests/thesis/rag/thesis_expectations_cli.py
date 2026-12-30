"""Build the multi-view expectations baseline live and print it as a table.

Skips filing indexing and every model call: SEC filings list and Company Facts,
yfinance prices, then the expectations views. Needs SEC_USER_AGENT.

    uv run python -m tests.thesis.rag.thesis_expectations_cli --asset MA [--asset ETSY]
"""

import argparse
import asyncio
from datetime import UTC, datetime

from app.composition.shared import get_sec_client
from app.composition.thesis import (
    get_thesis_company_facts_tool,
    get_thesis_expectations_tool,
    get_thesis_market_data_tool,
)
from app.market_data.sec_edgar_provider import latest_periodic_accession


def _money(value: float | None) -> str:
    return "-" if value is None else f"${value:,.2f}"


def _format(reading) -> str:
    if reading.value is None:
        return f"unavailable: {reading.unavailable_reason}"
    if reading.unit == "ratio":
        return f"{reading.value:+.1%}"
    if reading.unit == "rate_difference":
        return f"{reading.value * 100:+.1f} pp"
    if reading.unit == "multiple":
        return f"{reading.value:.2f}x"
    return f"{reading.value:g}"


async def _baseline(asset: str, as_of: datetime) -> None:
    sec = get_sec_client()
    cik = await sec.resolve_cik(asset)
    entity, filings = await sec.issuer_filings(cik, as_of)
    financials = await get_thesis_company_facts_tool().prepare(
        asset=asset,
        cik=cik,
        as_of=as_of,
        available_accessions={str(row["accessionNumber"]) for row in filings},
        latest_periodic_accession=latest_periodic_accession(filings),
    )
    market = await get_thesis_market_data_tool().prepare(asset, as_of)
    result = await get_thesis_expectations_tool().prepare(
        asset=asset,
        as_of=as_of,
        filings=filings,
        market=market,
        financials=financials,
    )
    print(f"\n== {asset} ({entity.name}) as of {as_of:%Y-%m-%d %H:%M} UTC ==")
    print(f"price {_money(result.reference_price)}", end="")
    if market.next_earnings:
        print(f"; next earnings {market.next_earnings.event_date}", end="")
    print()
    targets = result.targets
    if targets:
        print(
            f"analyst targets ({targets.firms} firms, {targets.window_days} days): "
            f"low {_money(targets.low)} | bear {_money(targets.bear)} | "
            f"median {_money(targets.median)} | bull {_money(targets.bull)} | "
            f"high {_money(targets.high)}"
        )
    if result.ratings:
        r = result.ratings
        print(
            f"ratings: strong buy {r.strong_buy}, buy {r.buy}, hold {r.hold}, "
            f"sell {r.sell}, strong sell {r.strong_sell}"
        )
    path = result.revenue_path
    if path:
        print(f"revenue path ({path.basis}):")
        for p in path.points:
            label = f"FY{p.fiscal_year}{'e' if p.source == 'consensus' else ''}"
            growth = "-" if p.growth is None else f"{p.growth:+.1%}"
            print(f"  {label:<8} ${p.revenue / 1e6:>10,.0f}M  {growth:>7}  {p.source}")
    for s in result.straddles:
        print(
            f"options: expiry {s.expiry}, strike {s.strike:g}, call {s.call_bid}/"
            f"{s.call_ask}, put {s.put_bid}/{s.put_ask}"
        )
    moves = ", ".join(
        f"{m.reaction_day}: {m.move:+.1%}" for m in result.past_earnings_moves
    )
    print(f"past earnings moves: {moves or '-'}")
    print("readings:")
    for reading in result.readings:
        period = f"  [{reading.period}]" if reading.period else ""
        print(f"  {reading.name:<40} {_format(reading)}{period}")
    if result.gaps:
        print("gaps:")
        for gap in result.gaps:
            print(f"  - {gap}")


async def _run(assets: list[str]) -> None:
    as_of = datetime.now(UTC)
    for asset in assets:
        await _baseline(asset.upper(), as_of)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--asset", action="append", required=True)
    asyncio.run(_run(parser.parse_args().asset))


if __name__ == "__main__":
    main()
