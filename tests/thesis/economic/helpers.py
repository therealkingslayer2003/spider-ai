"""Small hand-written histories, so every expected number can be checked by eye."""

from datetime import UTC, date, datetime, timedelta

from app.domain.schemas.asset_thesis import CompanyFactEvidence, FilingEvidence
from app.domain.schemas.economic_data import (
    BusinessLine,
    FinancialHistory,
    LineFigure,
    LineSource,
    PeriodFigure,
)
from app.workflows.asset_thesis.economic.filings import Passage, ReadFiling

AS_OF = datetime(2026, 12, 17, 21, 30, tzinfo=UTC)
QUARTERS = {  # (quarter, year): its last day, calendar fiscal year
    (q, y): date(y, *day)
    for y in (2024, 2025, 2026)
    for q, day in {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}.items()
}


def figure(metric, span, end, value, *, old_basis=False) -> PeriodFigure:
    days = {"quarter": 91, "year": 365, "year_to_date": 273}.get(span)
    return PeriodFigure(
        metric=metric,
        span=span,
        start=end - timedelta(days=days - 1) if days else None,
        end=end,
        value=value,
        old_basis=old_basis,
        evidence_ids=["fact-1"],
    )


def history(figures, *, latest=date(2026, 9, 30), years=None) -> FinancialHistory:
    return FinancialHistory(
        version="test",
        issuer_cik="0000000001",
        latest_accession="a",
        profit_measure="operating_income",
        year_ends=years or [date(2025, 12, 31), date(2024, 12, 31)],
        latest_quarter_end=latest,
        figures=figures,
        evidence=[
            CompanyFactEvidence(
                evidence_id="fact-1",
                url="https://www.sec.gov/x",
                retrieved_at=AS_OF,
                cik="0000000001",
                taxonomy="us-gaap",
                concept="Revenues",
                unit="USD",
                value=1,
                period_start=None,
                period_end=date(2026, 9, 30),
                filed_on=date(2026, 10, 29),
                form="10-Q",
                accession_number="0000000001-26-000001",
            )
        ],
    )


def line(name, quarters, *, year=None, nine=None, profit=None) -> BusinessLine:
    """``quarters``: {end: revenue}; ``year`` and ``nine``: (end, revenue)."""
    rows = [("revenue", 91, end, value) for end, value in quarters.items()]
    rows += [("revenue", 365, *year)] if year else []
    rows += [("revenue", 273, *nine)] if nine else []
    rows += [("profit", 91, end, value) for end, value in (profit or {}).items()]
    return BusinessLine(
        key=name,
        name=name,
        main=True,
        figures=[
            LineFigure(
                metric=metric,
                start=end - timedelta(days=days - 1),
                end=end,
                value=value,
            )
            for metric, days, end, value in rows
        ],
    )


def lines(*rows, form="10-Q") -> LineSource:
    return LineSource(
        form=form,
        accession_number="0000000001-26-000001",
        filed_on=date(2026, 10, 29),
        url="https://www.sec.gov/x",
        lines=list(rows),
        profit_concept="OperatingIncomeLoss",
    )


def passage(text, *, section="Legal Proceedings", key="p") -> Passage:
    return Passage(
        text=text,
        section=section,
        evidence=FilingEvidence(
            evidence_id=f"sec-chunk:{key}",
            url="https://www.sec.gov/x",
            retrieved_at=AS_OF,
            form="10-Q",
            accession_number="0000000001-26-000001",
            filed_on=date(2026, 10, 29),
            passage_locator="x",
        ),
    )


def filing(*passages) -> ReadFiling:
    return ReadFiling(
        form="10-Q",
        filed_on=date(2026, 10, 29),
        period_end=date(2026, 9, 30),
        passages=list(passages),
    )
