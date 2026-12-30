"""Thesis v1 contracts; no research execution or valuation calculations."""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.domain.schemas.asset_type import AssetType
from app.domain.schemas.market_expectations import (
    ExpectationReading,
    RevenuePath,
    TargetSummary,
)
from app.workflows.asset_snapshot.schemas import StockAssetSnapshot

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Rate = Annotated[
    FiniteFloat, Field(description="Decimal rate or ratio: 0.10 means 10%.")
]
EvidenceIds = Annotated[
    list[Text],
    Field(description="Stable IDs resolving to sources_and_evidence in this response."),
]
StanceItemId = Literal[
    "revenue_current_year",
    "revenue_next_year",
    "eps_current_year",
    "eps_next_year",
]
"""The consensus figures the Thesis takes a stance on; catalysts and risks link
to them. Years are the issuer's fiscal years as placed by the revenue path."""

FinancialMetric = Literal[
    "revenue",
    "operating_income",
    "net_income",
    "income_tax_expense",
    "income_before_tax",
    "depreciation_and_amortization",
    "capital_expenditures",
    "net_cash_from_operating_activities",
    "current_assets",
    "current_liabilities",
    "cash_and_cash_equivalents",
    "total_debt",
    "shares_outstanding",
    "eps_diluted",
]
"""Normalized SEC Company Facts metrics; amounts in USD, share counts in shares,
EPS in USD per share."""
EpsBasis = Literal["gaap", "adjusted"]
"""GAAP EPS is the reported figure; adjusted EPS leaves out items the company or
analysts call one-off. The two are different measures and never compared."""


def referenced_evidence_ids(value: object) -> set[str]:
    """Collect every evidence ID cited anywhere inside a contract object."""
    if isinstance(value, BaseModel):
        refs = set(getattr(value, "evidence_ids", []))
        for name in type(value).model_fields:
            refs.update(referenced_evidence_ids(getattr(value, name)))
        return refs
    if isinstance(value, list):
        return {ref for item in value for ref in referenced_evidence_ids(item)}
    return set()


class ThesisClaim(BaseModel):
    text: Text
    evidence_ids: EvidenceIds = Field(
        description="May be empty for analytical uncertainty; cite sourced facts."
    )


class ThesisEvidenceSource(BaseModel):
    evidence_id: Text = Field(
        description="Stable source/locator identity, not a list index or random run ID."
    )
    url: Text
    retrieved_at: AwareDatetime


class FilingEvidence(ThesisEvidenceSource):
    kind: Literal["filing"] = "filing"
    form: Literal["10-K", "10-Q", "8-K"]
    accession_number: Text
    filed_on: date
    passage_locator: Text = Field(
        description="Section, HTML anchor, or indexed chunk ID."
    )
    excerpt: Text | None = None
    exhibit: Text | None = Field(
        default=None,
        description="HTML exhibit identifier if applicable; url points to the exhibit.",
    )


class CompanyFactEvidence(ThesisEvidenceSource):
    kind: Literal["company_fact"] = "company_fact"
    accession_number: Text
    filed_on: date
    taxonomy: Text
    concept: Text
    unit: Text = Field(
        description="SEC fact unit, e.g. USD or shares; never scaled millions."
    )
    period_start: date | None = Field(
        default=None, description="Null for instant facts."
    )
    period_end: date
    value: FiniteFloat


class MarketPriceEvidence(ThesisEvidenceSource):
    kind: Literal["market_price"] = "market_price"
    provider: Text
    price_as_of: AwareDatetime = Field(
        description="Quote timestamp, not retrieval time."
    )


class MarketCalendarEvidence(ThesisEvidenceSource):
    """A scheduled corporate event from the market-data provider's calendar."""

    kind: Literal["market_calendar"] = "market_calendar"
    provider: Text
    event: Literal["earnings_date"]
    event_date: date
    observed_at: AwareDatetime = Field(
        description="When the schedule was observed; calendars have no history."
    )


class MarketExpectationsEvidence(ThesisEvidenceSource):
    """A snapshot of what analysts, options traders or short sellers expect."""

    kind: Literal["market_expectations"] = "market_expectations"
    provider: Text
    view: Literal[
        "analyst_targets",
        "analyst_estimates",
        "analyst_ratings",
        "options_implied_move",
        "short_interest",
    ]
    observed_at: AwareDatetime = Field(
        description="When the snapshot was taken; most views have no history."
    )


ThesisEvidence = Annotated[
    FilingEvidence
    | CompanyFactEvidence
    | MarketPriceEvidence
    | MarketCalendarEvidence
    | MarketExpectationsEvidence,
    Field(discriminator="kind"),
]


class CorpusCoverage(BaseModel):
    status: Literal["complete", "partial", "unavailable", "not_applicable"]
    explanation: Text = Field(
        description="What was covered and why anything is missing or not applicable."
    )
    evidence_ids: EvidenceIds


class ThesisDataCoverage(BaseModel):
    latest_10k: CorpusCoverage
    subsequent_10q: CorpusCoverage = Field(
        description="Latest 10-Q only if filed after the latest 10-K."
    )
    recent_8k_and_html_exhibits: CorpusCoverage
    company_facts: CorpusCoverage
    market_price: CorpusCoverage
    filing_lookback_days: Literal[90] = 90
    complete_financial_years: list[int] = Field(
        max_length=3,
        description="Complete fiscal years covered by Company Facts; target three.",
    )
    limitations: list[Text]


class WatchLocation(BaseModel):
    """Where a signal would first show up in SEC filings."""

    form: Literal["8-K", "10-Q", "10-K"]
    item: Text | None = Field(
        default=None, description="8-K item number, e.g. 2.02 for results."
    )
    expected_by: date | None = Field(
        default=None, description="Set by code from the earnings calendar."
    )


class InvalidationSignal(BaseModel):
    """An observable development that would change a stance or the thesis."""

    signal: Text
    direction_if_seen: Literal["above", "below"] | None = Field(
        default=None,
        description="Which way the linked consensus items would move if seen.",
    )
    where: WatchLocation


class ConsensusFigure(BaseModel):
    """One analyst consensus figure, copied by code from the expectations data."""

    item: StanceItemId
    fiscal_year: int
    unit: Literal["USD", "USD_per_share"]
    average: FiniteFloat
    low: FiniteFloat
    high: FiniteFloat
    analysts: int = Field(ge=1)
    growth: Rate | None = Field(
        description="Change from the prior fiscal year; null across bases."
    )
    eps_basis: EpsBasis | None = Field(
        default=None,
        description=(
            "Code: which EPS analysts forecast, found by comparing their prior-year "
            "EPS with the reported one. Null for revenue or when unknown."
        ),
    )
    evidence_ids: EvidenceIds


class StanceComparison(BaseModel):
    """Like-for-like figures for one consensus item, computed in code.

    Reported months are compared with the same months a year earlier, then
    turned into the growth the rest of the year needs to meet the consensus.
    """

    months_reported: int | None = None
    reported_growth: Rate | None = Field(
        default=None, description="Year to date against the same months last year."
    )
    needed_growth: Rate | None = Field(
        default=None,
        description="Growth the remaining months need to meet the consensus average.",
    )
    needed_growth_low: Rate | None = None
    needed_growth_high: Rate | None = None
    method: Literal["reported", "implied_by_estimates"] = Field(
        default="reported",
        description=(
            "reported: SEC figures. implied_by_estimates: analysts' full year minus "
            "their last quarter, used when SEC figures are on another basis."
        ),
    )
    gaap_eps_growth: Rate | None = Field(
        default=None, description="Reported EPS, same months, next to adjusted EPS."
    )
    pace: Literal["ahead", "on_pace", "behind"] | None = Field(
        default=None,
        description=(
            "Reported growth above, inside, or below the growth needed for the "
            "analysts' range."
        ),
    )
    pace_unavailable_reason: Text | None = None
    guidance_vs_consensus: FiniteFloat | None = None
    guidance_reading: Literal["above", "in_line", "below"] | None = None
    evidence_ids: EvidenceIds = Field(default_factory=list)


Confidence = Literal["low", "medium", "high"]


class ConsensusSignal(BaseModel):
    """One computed comparison for a consensus figure, and how it reads alone."""

    name: Literal[
        "results_so_far",
        "last_quarter_needed",
        "company_guidance",
        "growth_trend",
        "margin_support",
        "estimate_revisions",
    ]
    reading: Literal["above", "in_line", "below"] | None = Field(
        description="Where it points by itself; null when it only gives context."
    )
    text: Text
    evidence_ids: EvidenceIds


class StancePoint(BaseModel):
    """One argument for a result above, or below, the consensus."""

    claim: ThesisClaim
    kind: Literal["fact", "inference"] = Field(
        description="Code: inference when the claim says what could happen."
    )
    effect: Text = Field(description="Model inference: how it would move the figure.")
    weight: Literal["light", "heavy"]


class StanceCheck(BaseModel):
    status: Literal["kept", "downgraded"]
    notes: list[Text] = Field(default_factory=list)


class ExpectationStance(BaseModel):
    """Whether the evidence points above, in line with, or below consensus.

    The model argues both sides, weighs them in ``reasoning``, and commits.
    ``unclear`` is written only by code, when a check rejects the stance.
    """

    item: StanceItemId
    consensus: ConsensusFigure
    stance: Literal["above", "in_line", "below", "unclear"]
    confidence: Confidence | None = Field(
        default=None,
        description="The model's own level, capped by how many signals agree.",
    )
    signals: list[ConsensusSignal] = Field(default_factory=list)
    case_above: list[StancePoint] = Field(default_factory=list)
    case_below: list[StancePoint] = Field(default_factory=list)
    reasoning: ThesisClaim
    comparison: StanceComparison | None = None
    would_change_if: InvalidationSignal | None
    resolves_on: Text = Field(
        description="The report that will grade the stance, e.g. 'FY2027 10-K'."
    )
    check: StanceCheck


class ShortThesisOverview(BaseModel):
    investment_thesis: ThesisClaim = Field(
        description="The points below joined into one paragraph."
    )
    investment_thesis_points: list[ThesisClaim] = Field(
        default_factory=list,
        description="What it does, what the price reflects, the case, what to watch.",
    )
    stances: list[ExpectationStance] = Field(
        description="One stance per consensus figure that exists; may be empty."
    )
    principal_limitations: list[ThesisClaim]


class BusinessLineExposure(BaseModel):
    """One disclosed business line and its share of revenue."""

    business_line: Text
    revenue_share: Annotated[Rate, Field(ge=0, le=1)] | None = Field(
        description="Share of total revenue for the stated period."
    )
    share_unavailable_reason: Text | None = None
    period_end: date | None = Field(
        description="End of the period the revenue share describes."
    )
    evidence_ids: EvidenceIds

    @model_validator(mode="after")
    def validate_share(self) -> Self:
        if (self.revenue_share is None) != (self.share_unavailable_reason is not None):
            raise ValueError(
                "Provide share_unavailable_reason exactly when revenue_share is null."
            )
        if self.revenue_share is not None and (
            self.period_end is None or not self.evidence_ids
        ):
            raise ValueError("A revenue share requires a period and evidence.")
        return self


class WorkingHypothesis(BaseModel):
    """The one change most likely to make results differ from expectations.

    ``observed_facts`` are sourced; ``statement`` and the alternative explanation
    are inferences from them.
    """

    observed_facts: list[ThesisClaim] = Field(default_factory=list, max_length=3)
    statement: ThesisClaim
    affected_items: list[StanceItemId] = Field(min_length=1)
    strongest_alternative_explanation: ThesisClaim
    status: Literal["supported", "untested"] = Field(
        description="untested when the effect or its scale cannot yet be established."
    )


class ThesisAssetOverview(BaseModel):
    business_description: ThesisClaim
    main_economic_drivers: list[ThesisClaim]
    historical_financial_context: list[ThesisClaim]
    exposure_map: list[BusinessLineExposure] = Field(
        description="Disclosed business lines used to judge event materiality."
    )
    working_hypothesis: WorkingHypothesis


class FinancialValue(BaseModel):
    value: FiniteFloat | None = Field(
        description="Unscaled value in this field's units; null if unavailable."
    )
    unavailable_reason: Text | None = None

    @model_validator(mode="after")
    def explain_missing_value(self) -> Self:
        if (self.value is None) != (self.unavailable_reason is not None):
            raise ValueError("Provide unavailable_reason exactly when value is null.")
        return self


class ThesisFinancialInput(FinancialValue):
    metric: FinancialMetric
    period_start: date | None = Field(
        default=None, description="Null for instant facts."
    )
    period_end: date
    unit: Literal["USD", "shares", "USD_per_share"]
    evidence_ids: EvidenceIds

    @model_validator(mode="after")
    def validate_sourced_input(self) -> Self:
        if self.value is not None and not self.evidence_ids:
            raise ValueError("Available financial inputs require evidence.")
        expected_unit = {
            "shares_outstanding": "shares",
            "eps_diluted": "USD_per_share",
        }.get(self.metric, "USD")
        if self.unit != expected_unit:
            raise ValueError(f"{self.metric} must use {expected_unit}.")
        return self


class ThesisReferencePrice(FinancialValue):
    as_of: AwareDatetime | None = Field(
        description="Quote time; null if no quote is available."
    )
    currency: Literal["USD"] = "USD"
    evidence_ids: EvidenceIds

    @model_validator(mode="after")
    def validate_quote(self) -> Self:
        if self.value is not None:
            if self.value <= 0 or self.as_of is None or not self.evidence_ids:
                raise ValueError(
                    "An available price must be positive, dated, and sourced."
                )
        return self


class ThesisExposure(BaseModel):
    """How much an event or risk matters, judged against the exposure map."""

    affected_business_line: Text | None = Field(
        description="Exposure-map line; null when the mapping is unresolved."
    )
    materiality: Literal["material", "immaterial", "undetermined"]
    basis: Text = Field(
        description=(
            "Numerator vs comparable denominator, charges, impairments, or "
            "commitments, or why scale cannot be established."
        )
    )
    undisclosed: list[Text] = Field(
        description="Amounts or mappings the filings do not disclose."
    )
    evidence_ids: EvidenceIds

    @model_validator(mode="after")
    def require_evidence_for_judgment(self) -> Self:
        # Missing disclosure is not zero exposure: only cited evidence can settle it.
        if self.materiality != "undetermined" and not self.evidence_ids:
            raise ValueError("A materiality judgment requires evidence.")
        return self


class ThesisCatalyst(BaseModel):
    title: Text
    disclosed_event: Text
    disclosed_on: date
    event_date: date | None = Field(
        default=None, description="Null when not disclosed."
    )
    status: Literal["realized", "guided", "conditional"]
    direction: Literal["positive", "negative", "mixed", "unclear"]
    potential_business_impact: Text = Field(
        description="Inference: economic effect only; never a price prediction."
    )
    exposure: ThesisExposure
    linked_items: list[StanceItemId] = Field(
        description="Consensus items the event could move; empty when none."
    )
    horizon: Text
    evidence_ids: EvidenceIds = Field(min_length=1)


class ThesisRisk(BaseModel):
    observable_risk: Text = Field(description="What the filing discloses.")
    potential_impact: Text | None = Field(
        default=None, description="Inference: how it could move the affected items."
    )
    open_question: Text = Field(
        description=(
            "What is unknown about how this risk plays out (timing, likelihood, "
            "terms); missing amounts belong in exposure.undisclosed."
        )
    )
    affected_items: list[StanceItemId] = Field(min_length=1)
    exposure: ThesisExposure
    invalidation_signals: list[InvalidationSignal] = Field(
        min_length=1,
        description="Observable signals; numeric thresholds only when justified.",
    )
    evidence_ids: EvidenceIds


class ThesisRisksAndInvalidation(BaseModel):
    risks: list[ThesisRisk]
    thesis_gaps: list[ThesisClaim] = Field(
        description=(
            "Evidence gaps that limit testing the thesis as a whole, not tied to "
            "one risk; analytical gaps may have no citation."
        )
    )


class PositionMetric(FinancialValue):
    """One code-computed figure behind a current-position reading."""

    metric: Text
    unit: Literal[
        "USD",
        "USD_per_share",
        "ratio",
        "shares",
        "count",
        "rate_difference",
        "multiple",
    ]
    period_end: date | None = None
    evidence_ids: EvidenceIds

    @model_validator(mode="after")
    def require_evidence(self) -> Self:
        if self.value is not None and not self.evidence_ids:
            raise ValueError("An available position metric requires evidence.")
        return self


class PositionReading(BaseModel):
    summary: ThesisClaim = Field(description="Plain-language reading for investors.")
    metrics: list[PositionMetric]


class ThesisCurrentPosition(BaseModel):
    """Separate readings, mostly computed in code; never a buy/sell verdict."""

    business_health: PositionReading
    expectations: PositionReading
    recent_changes: PositionReading
    price_context: PositionReading


class GuidanceItem(BaseModel):
    """Management's own outlook, extracted from an earnings release."""

    metric: Literal["revenue", "eps", "operating_margin", "other"]
    statement: Text = Field(description="The outlook as management states it.")
    period: Text = Field(description="The period it covers, e.g. 'Q4 2026'.")
    fiscal_year: int | None = None
    low: FiniteFloat | None = None
    high: FiniteFloat | None = None
    unit: Literal["USD", "USD_per_share", "growth_rate", "margin"] | None = Field(
        default=None, description="Unit of low/high; USD values are unscaled."
    )
    eps_basis: EpsBasis | None = None
    vs_consensus: FiniteFloat | None = Field(
        default=None,
        description=(
            "Code: guidance midpoint (or its only bound) / consensus average - 1, "
            "for the same item and the same EPS basis."
        ),
    )
    evidence_ids: EvidenceIds = Field(min_length=1)


class ConsensusFreshness(BaseModel):
    """Has the price, and the consensus, caught up with recent events?"""

    label: Literal[
        "no_recent_events",
        "priced_in",
        "catching_up",
        "mixed",
        "no_reaction",
        "unknown",
    ]
    explanation: Text
    window_start: date | None = None
    events: list[Text] = Field(default_factory=list)
    abnormal_move: FiniteFloat | None = Field(
        default=None, description="Stock return minus benchmark return."
    )
    reaction: FiniteFloat | None = Field(
        default=None, description="abnormal_move / (typical daily move x sqrt(days))."
    )
    firms_updated_share: FiniteFloat | None = Field(
        default=None, description="Covering firms with a new target since the window."
    )
    evidence_ids: EvidenceIds = Field(default_factory=list)


class ThesisMarketExpectations(BaseModel):
    """What the price reflects, computed in code from the expectations data."""

    reference_price: ThesisReferencePrice
    analyst_targets: TargetSummary | None
    revenue_path: RevenuePath | None
    consensus: list[ConsensusFigure]
    readings: list[ExpectationReading]
    guidance: list[GuidanceItem]
    freshness: ConsensusFreshness
    evidence_ids: EvidenceIds = Field(
        description="Sources of the analyst price targets."
    )
    limitations: list[Text]


class StockAssetThesis(BaseModel):
    asset: Text
    asset_type: Literal[AssetType.STOCK] = AssetType.STOCK
    company_name: Text
    cik: str | None = Field(default=None, pattern=r"^\d{10}$")
    researched_at: AwareDatetime
    data_coverage: ThesisDataCoverage
    current_position: ThesisCurrentPosition
    short_thesis_overview: ShortThesisOverview
    asset_overview: ThesisAssetOverview
    market_expectations: ThesisMarketExpectations
    current_catalysts: list[ThesisCatalyst]
    thesis_risks_and_invalidation: ThesisRisksAndInvalidation
    sources_and_evidence: list[ThesisEvidence]

    @model_validator(mode="after")
    def validate_evidence_references(self) -> Self:
        ids = [source.evidence_id for source in self.sources_and_evidence]
        if len(ids) != len(set(ids)):
            raise ValueError("Evidence IDs must be unique.")

        unknown = referenced_evidence_ids(self) - set(ids)
        if unknown:
            raise ValueError(f"Unknown evidence IDs: {', '.join(sorted(unknown))}")
        return self


class AssetThesisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset: str = Field(
        ...,
        min_length=1,
        max_length=32,
        description="Stock ticker, symbol, or identifier.",
        examples=["NVDA"],
    )
    asset_type: Literal[AssetType.STOCK] = Field(..., examples=[AssetType.STOCK])
    snapshot_context: StockAssetSnapshot | None = Field(
        default=None,
        description="Optional same-asset background; not required or primary evidence.",
    )

    @field_validator("asset")
    @classmethod
    def normalize_asset(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Asset must not be empty.")
        return cleaned.upper()

    @model_validator(mode="after")
    def validate_snapshot_context(self) -> Self:
        if self.snapshot_context is not None and (
            self.snapshot_context.asset.strip().upper() != self.asset
            or self.snapshot_context.asset_type != AssetType.STOCK
        ):
            raise ValueError(
                "Snapshot context must describe the requested stock asset."
            )
        return self
