"""What different groups expect from a company: normalized, sourced views.

Internal contracts carried in Thesis workflow state and stored as source
records. Every view is optional: a missing view carries a reason in ``gaps``,
never a zero. All amounts are USD; rates are decimals (0.10 = 10%).
"""

from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, FiniteFloat, StringConstraints

from app.domain.schemas.asset_thesis import MarketExpectationsEvidence

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
EstimatePeriod = Literal["current_quarter", "next_quarter", "current_year", "next_year"]


class AnalystTargetAction(BaseModel):
    """One firm's published price target change (or initiation)."""

    firm: Text
    announced_at: AwareDatetime
    price_target: FiniteFloat = Field(gt=0)
    prior_price_target: FiniteFloat | None = Field(default=None, gt=0)
    rating: Text | None = None


class AnalystEstimate(BaseModel):
    """Consensus for one metric and period, as the provider aggregates it."""

    period: EstimatePeriod
    metric: Literal["revenue", "eps"]
    average: FiniteFloat
    low: FiniteFloat
    high: FiniteFloat
    analysts: int = Field(ge=1)
    year_ago: FiniteFloat | None = None


class EstimateRevisions(BaseModel):
    """How many analysts raised or cut their EPS estimate recently."""

    period: EstimatePeriod
    up_7_days: int = Field(ge=0)
    up_30_days: int = Field(ge=0)
    down_7_days: int = Field(ge=0)
    down_30_days: int = Field(ge=0)


class RatingCounts(BaseModel):
    strong_buy: int = Field(ge=0)
    buy: int = Field(ge=0)
    hold: int = Field(ge=0)
    sell: int = Field(ge=0)
    strong_sell: int = Field(ge=0)


class StraddleQuote(BaseModel):
    """At-the-money call + put for one expiry, nearest strike with both quotes."""

    expiry: date
    strike: FiniteFloat = Field(gt=0)
    call_bid: FiniteFloat = Field(ge=0)
    call_ask: FiniteFloat = Field(ge=0)
    put_bid: FiniteFloat = Field(ge=0)
    put_ask: FiniteFloat = Field(ge=0)


class ShortInterest(BaseModel):
    share_of_float: FiniteFloat = Field(ge=0, le=1)
    days_to_cover: FiniteFloat | None = Field(default=None, ge=0)
    reported_on: date | None = None


class StockSplit(BaseModel):
    """A share split effective on ``day``: each share became ``ratio`` shares."""

    day: date
    ratio: FiniteFloat = Field(gt=0)


class ExpectationsSnapshot(BaseModel):
    """Everything one provider returned at ``observed_at``; stored as-is."""

    provider: Text
    observed_at: AwareDatetime
    target_actions: list[AnalystTargetAction] = Field(default_factory=list)
    estimates: list[AnalystEstimate] = Field(default_factory=list)
    revisions: list[EstimateRevisions] = Field(default_factory=list)
    ratings: RatingCounts | None = None
    earnings_on: date | None = Field(
        default=None, description="Next earnings date the straddles bracket."
    )
    straddles: list[StraddleQuote] = Field(
        default_factory=list,
        description="Last expiry before and first expiry after earnings.",
    )
    short_interest: ShortInterest | None = None
    splits: list[StockSplit] = Field(
        default_factory=list, description="Dated split history, oldest first."
    )
    gaps: list[Text] = Field(default_factory=list)


class PastEarningsMove(BaseModel):
    """How far the stock moved on an earnings release (8-K Item 2.02)."""

    accession: Text
    released_at: AwareDatetime
    reaction_day: date
    move: FiniteFloat = Field(description="Close-to-close change on reaction day.")


class TargetSummary(BaseModel):
    """Each firm's latest target in the window, summarized in code."""

    firms: int = Field(ge=1)
    window_days: int = Field(ge=1)
    low: FiniteFloat
    high: FiniteFloat
    median: FiniteFloat
    bear: FiniteFloat | None = Field(
        default=None, description="25th percentile; null below the split minimum."
    )
    bull: FiniteFloat | None = Field(
        default=None, description="75th percentile; null below the split minimum."
    )
    latest_by_firm: list[AnalystTargetAction] = Field(
        description="Targets in the price feed's share units (split-adjusted)."
    )


class RevenuePoint(BaseModel):
    """One fiscal year of revenue: reported (SEC) or expected (consensus)."""

    fiscal_year: int = Field(description="Calendar year in which the fiscal year ends.")
    source: Literal["reported", "consensus"]
    revenue: FiniteFloat
    low: FiniteFloat | None = Field(default=None, description="Lowest estimate.")
    high: FiniteFloat | None = Field(default=None, description="Highest estimate.")
    analysts: int | None = Field(default=None, ge=1)
    growth: FiniteFloat | None = Field(
        description="Change from the previous fiscal year; null across bases."
    )
    evidence_ids: list[Text] = Field(default_factory=list)


class RevenuePath(BaseModel):
    """Reported fiscal years then consensus years, on one fiscal calendar.

    Analysts' prior-year revenue must match a reported SEC fiscal year (within
    the tolerance) for the two sources to share a base; otherwise growth is not
    computed across them.
    """

    basis: Literal["matched", "mismatch", "reported_only", "consensus_only"]
    basis_note: Text | None = None
    points: list[RevenuePoint] = Field(description="Oldest fiscal year first.")


class ExpectationReading(BaseModel):
    """One code-computed comparison the Thesis is built around."""

    name: Literal[
        "analyst_median_upside",
        "analyst_bull_bear_spread",
        "analyst_firms",
        "consensus_revenue_growth_current_year",
        "reported_revenue_growth_last_year",
        "revenue_growth_two_year_average",
        "revenue_growth_acceleration",
        "eps_revision_balance_30_days",
        "options_implied_move",
        "typical_earnings_move",
        "implied_vs_typical_move",
        "short_share_of_float",
    ]
    value: FiniteFloat | None
    unit: Literal["ratio", "count", "multiple", "rate_difference"] = Field(
        description="rate_difference: one decimal rate minus another (0.05 = 5 pp)."
    )
    period: Text | None = Field(
        default=None, description="Fiscal years compared, e.g. 'FY2026e vs FY2025'."
    )
    unavailable_reason: Text | None = None
    evidence_ids: list[Text] = Field(default_factory=list)


class PreparedExpectations(BaseModel):
    """The multi-view baseline for one research run."""

    provider: Text
    observed_at: AwareDatetime | None = Field(
        description="Snapshot time; null when no snapshot exists for as_of."
    )
    reference_price: FiniteFloat | None
    targets: TargetSummary | None
    estimates: list[AnalystEstimate]
    revisions: list[EstimateRevisions]
    ratings: RatingCounts | None
    revenue_path: RevenuePath | None
    implied_move: FiniteFloat | None = Field(
        description=(
            "Expected absolute move on earnings day priced by options, with "
            "ordinary volatility removed using the expiry before earnings."
        )
    )
    straddles: list[StraddleQuote]
    short_interest: ShortInterest | None
    past_earnings_moves: list[PastEarningsMove]
    readings: list[ExpectationReading]
    evidence: list[MarketExpectationsEvidence]
    gaps: list[Text] = Field(default_factory=list)
