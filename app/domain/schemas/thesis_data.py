"""Normalized research inputs prepared before Thesis analysis.

These are internal, bounded contracts carried in workflow state and stored as
reusable source records. They are not part of the public Thesis response.
"""

from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, FiniteFloat, StringConstraints

from app.domain.schemas.asset_thesis import (
    CompanyFactEvidence,
    MarketCalendarEvidence,
    MarketPriceEvidence,
    ThesisFinancialInput,
)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Cik = Annotated[str, StringConstraints(pattern=r"^\d{10}$")]


class SecEntity(BaseModel):
    """Issuer identity from the SEC submissions feed."""

    cik: Cik
    name: Text
    sic: Text | None = None
    sic_description: Text | None = None
    fiscal_year_end: Text | None = Field(
        default=None, description="Fiscal year end as MMDD, as reported by the SEC."
    )


class PreparedFilingCorpus(BaseModel):
    """Reference to a ready, indexed filing corpus; text stays in RAG storage."""

    corpus_id: Text
    index_version: Text
    issuer_cik: Cik
    accession_numbers: list[Text] = Field(min_length=1)


class PreparedFinancials(BaseModel):
    """Normalized SEC Company Facts filtered to filings available by as_of."""

    normalizer_version: Text
    issuer_cik: Cik
    latest_periodic_accession: Text | None = Field(
        description="Latest 10-K/10-Q (or amendment) accession available by as_of."
    )
    fiscal_year_ends: list[date] = Field(
        max_length=3, description="Complete fiscal years with revenue, newest first."
    )
    annual: list[ThesisFinancialInput] = Field(
        description="Duration metrics for each complete fiscal year."
    )
    history: list[ThesisFinancialInput] = Field(
        default_factory=list,
        description=(
            "Revenue and operating income for up to eight complete fiscal years, "
            "newest first; the source of the valuation's low/high operating cases."
        ),
    )
    balance_sheet: list[ThesisFinancialInput] = Field(
        description="Instants at each fiscal year end and the latest reported date."
    )
    quarterly: list[ThesisFinancialInput] = Field(
        description="Latest three-month quarter and the same quarter a year earlier."
    )
    evidence: list[CompanyFactEvidence]
    reports_us_gaap: bool
    reports_usd: bool
    gaps: list[Text] = Field(default_factory=list)


class PriceBar(BaseModel):
    day: date
    close: FiniteFloat = Field(gt=0)
    dividend: FiniteFloat = Field(default=0, ge=0, description="Cash dividend paid.")


class MarketQuote(BaseModel):
    price: FiniteFloat = Field(gt=0)
    price_as_of: AwareDatetime = Field(description="Bar end time, never after as_of.")
    basis: Literal["intraday_minute", "daily_close"]
    evidence: MarketPriceEvidence


class PreparedMarketData(BaseModel):
    """One price source: quote, daily history, and the next earnings date."""

    provider: Text
    quote: MarketQuote | None
    daily_history: list[PriceBar] = Field(
        description="Daily closes and dividends up to as_of, oldest first."
    )
    history_evidence: MarketPriceEvidence | None
    next_earnings: MarketCalendarEvidence | None = Field(
        default=None, description="Next scheduled earnings date on or after as_of."
    )
    gaps: list[Text] = Field(default_factory=list)
