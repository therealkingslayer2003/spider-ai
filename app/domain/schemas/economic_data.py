"""Code-prepared inputs of the economic thesis: history, lines, peers.

Internal contracts. Every figure is copied or computed from SEC facts and keeps
the IDs of the records it came from; a missing figure is absent, never zero.
"""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, FiniteFloat, StringConstraints

from app.domain.schemas.asset_thesis import CompanyFactEvidence

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

Span = Literal["year", "year_to_date", "quarter", "instant"]
ProfitMeasure = Literal["operating_income", "pre_tax_income"]


class PeriodFigure(BaseModel):
    """One metric for one period, reported or derived from two reported spans."""

    metric: Text
    span: Span
    start: date | None = None
    end: date
    value: FiniteFloat
    derived: bool = Field(
        default=False, description="Year minus nine months, or a similar difference."
    )
    old_basis: bool = Field(
        default=False,
        description=(
            "Reported before the company restated this metric, for example because "
            "it sold a business; not comparable with later figures."
        ),
    )
    evidence_ids: list[Text] = Field(min_length=1)

    @property
    def days(self) -> int:
        return 0 if self.start is None else (self.end - self.start).days + 1


class FinancialHistory(BaseModel):
    """Up to five fiscal years, nine quarters, and the year to date."""

    version: Text
    issuer_cik: Text
    latest_accession: Text | None
    profit_measure: ProfitMeasure
    year_ends: list[date] = Field(description="Complete fiscal years, newest first.")
    latest_quarter_end: date | None
    figures: list[PeriodFigure]
    evidence: list[CompanyFactEvidence]
    gaps: list[Text] = Field(default_factory=list)

    def get(self, metric: str, span: Span, end: date | None) -> PeriodFigure | None:
        """The figure whose period ends within a week of ``end``."""
        if end is None:
            return None
        return next(
            (
                f
                for f in self.figures
                if f.metric == metric and f.span == span and abs((f.end - end).days) < 8
            ),
            None,
        )

    def series(self, metric: str, span: Span) -> list[PeriodFigure]:
        """Newest first."""
        return sorted(
            (f for f in self.figures if f.metric == metric and f.span == span),
            key=lambda f: f.end,
            reverse=True,
        )


class LineFigure(BaseModel):
    """Revenue or profit of one business line for one period."""

    metric: Literal["revenue", "profit"]
    start: date
    end: date
    value: FiniteFloat

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


class BusinessLine(BaseModel):
    """One disclosed line; ``main`` lines together make up total revenue."""

    key: Text = Field(description="XBRL member, stable across filings.")
    name: Text
    main: bool
    figures: list[LineFigure]


class LineSource(BaseModel):
    """The filing a line table came from."""

    form: Literal["10-K", "10-Q"]
    accession_number: Text
    filed_on: date
    url: Text
    lines: list[BusinessLine]
    profit_concept: Text | None = None


class PeerFigures(BaseModel):
    """A peer's latest twelve months from its own SEC facts."""

    ticker: Text
    name: Text
    period_end: date
    revenue: FiniteFloat
    revenue_growth: FiniteFloat | None
    profit_margin: FiniteFloat | None
    evidence: list[CompanyFactEvidence]
