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

from app.domain.schemas.asset_snapshot import AssetType, StockAssetSnapshot

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Rate = Annotated[
    FiniteFloat, Field(description="Decimal rate or ratio: 0.10 means 10%.")
]
EvidenceIds = Annotated[
    list[Text],
    Field(description="Stable IDs resolving to sources_and_evidence in this response."),
]
ValuationAssumptionId = Literal[
    "revenue_growth",
    "operating_margin",
    "tax_rate",
    "depreciation_and_amortization_to_revenue",
    "capital_expenditures_to_revenue",
    "change_in_working_capital_to_revenue",
    "discount_rate",
    "terminal_growth_rate",
]
"""Stable IDs of DCF inputs that hypotheses, catalysts, and risks link to."""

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
]
"""Normalized SEC Company Facts metrics; amounts in USD, share counts in shares."""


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


class ShortThesisOverview(BaseModel):
    investment_thesis: ThesisClaim
    valuation_conclusion: Literal[
        "undervalued", "fairly_valued", "overvalued", "uncertain", "not_applicable"
    ] = Field(
        description=(
            "Code-assigned label vs the model range; uncertain is never an execution "
            "status; not_applicable only when the valuation model does not apply."
        )
    )
    valuation_rationale: ThesisClaim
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
    """The one material change carried from the overview into valuation."""

    statement: ThesisClaim
    affected_assumptions: list[ValuationAssumptionId] = Field(min_length=1)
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
    unit: Literal["USD", "shares"]
    evidence_ids: EvidenceIds

    @model_validator(mode="after")
    def validate_sourced_input(self) -> Self:
        if self.value is not None and not self.evidence_ids:
            raise ValueError("Available financial inputs require evidence.")
        expected_unit = "shares" if self.metric == "shares_outstanding" else "USD"
        if self.unit != expected_unit:
            raise ValueError(f"{self.metric} must use {expected_unit}.")
        return self


class DcfForecastAssumptions(BaseModel):
    """Explicit yearly assumptions; all rates/ratios use decimals (0.10 = 10%)."""

    year: int = Field(
        ge=1, le=5, description="Forecast year offset from the historical base."
    )
    revenue_growth: Rate = Field(gt=-1)
    operating_margin: Rate
    tax_rate: Rate = Field(ge=0, le=1)
    depreciation_and_amortization_to_revenue: Rate = Field(ge=0)
    capital_expenditures_to_revenue: Rate = Field(ge=0)
    change_in_working_capital_to_revenue: Rate = Field(
        description="Change in operating working capital / revenue; positive uses cash."
    )


class DcfAssumptions(BaseModel):
    """Five forecast years plus terminal growth; annual rates are decimals."""

    discount_rate: Rate = Field(
        gt=0, description="Explicit annual WACC; never auto-estimated."
    )
    terminal_growth_rate: Rate = Field(gt=-1)
    forecast_years: list[DcfForecastAssumptions] = Field(min_length=5, max_length=5)

    @model_validator(mode="after")
    def validate_fixed_dcf(self) -> Self:
        if [year.year for year in self.forecast_years] != [1, 2, 3, 4, 5]:
            raise ValueError("Forecast assumptions must be ordered years 1 through 5.")
        if self.terminal_growth_rate >= self.discount_rate:
            raise ValueError("Terminal growth must be below the discount rate.")
        return self


class DcfAssumptionBasis(BaseModel):
    config_version: Text = Field(
        description="Policy version used to derive forecasts and select DCF parameters."
    )
    values: DcfAssumptions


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


class DcfResults(BaseModel):
    forecast_fcff: list[FinancialValue] = Field(
        min_length=5,
        max_length=5,
        description="Calculated FCFF in USD, ordered forecast years 1 through 5.",
    )
    terminal_value: FinancialValue = Field(
        description="Terminal enterprise value in USD at the end of forecast year 5."
    )
    enterprise_value: FinancialValue = Field(
        description="Calculated enterprise value, USD."
    )
    equity_value: FinancialValue = Field(description="Calculated equity value, USD.")
    intrinsic_value_per_share: FinancialValue = Field(
        description="Calculated USD per share."
    )
    upside_downside: FinancialValue = Field(
        description="Intrinsic value / reference price - 1; 0.10 means 10% upside."
    )


ScenarioId = Literal["low", "base", "high"]


class DcfOperatingCase(BaseModel):
    """Revenue growth and operating margin of one operating case (year 1)."""

    case: ScenarioId
    basis: Literal["company_history", "policy_delta", "selected_assumptions"] = Field(
        description=(
            "company_history: weakest/strongest reported year; policy_delta: base "
            "-/+ the configured step; selected_assumptions: the base DCF inputs."
        )
    )
    first_year_revenue_growth: Rate = Field(gt=-1)
    operating_margin: Rate
    history_first_fiscal_year_end: date | None = None
    history_last_fiscal_year_end: date | None = None
    evidence_ids: EvidenceIds


class DcfSensitivityPoint(BaseModel):
    operating_case: ScenarioId = Field(
        default="base",
        description="Operating case whose growth and margin this point uses.",
    )
    discount_rate: Rate = Field(gt=0)
    terminal_growth_rate: Rate = Field(gt=-1)
    intrinsic_value_per_share: FinancialValue = Field(
        description="Calculated USD per share; explain null for invalid scenarios."
    )

    @model_validator(mode="after")
    def reject_undefined_terminal_value(self) -> Self:
        if (
            self.terminal_growth_rate >= self.discount_rate
            and self.intrinsic_value_per_share.value is not None
        ):
            raise ValueError("Sensitivity requires null when growth is not below WACC.")
        return self


class PriceImpliedView(BaseModel):
    """Reverse DCF: growth the reference price implies, calculated in Python."""

    implied_annual_revenue_growth: Rate = Field(gt=-1)
    forecast_years: int = Field(ge=1, le=10)
    held_constant: list[ValuationAssumptionId] = Field(
        description="DCF inputs kept at the base assumptions while solving for growth."
    )
    historical_revenue_growth: FinancialValue = Field(
        description="Annualized revenue growth over the covered fiscal years."
    )
    evidence_ids: EvidenceIds


class HistoricalMultiple(BaseModel):
    """Current multiple compared with the company's own history, not peers."""

    metric: Literal["price_to_earnings", "ev_to_ebit", "ev_to_revenue"]
    current: FinancialValue
    historical_median: FinancialValue
    history_start: date | None = None
    history_end: date | None = None
    evidence_ids: EvidenceIds

    @model_validator(mode="after")
    def validate_history(self) -> Self:
        if self.historical_median.value is not None and (
            self.history_start is None or self.history_end is None
        ):
            raise ValueError("A historical median requires its history window.")
        return self


class ScenarioChoice(BaseModel):
    """The scenario chosen for one assumption the working hypothesis affects."""

    assumption: ValuationAssumptionId
    scenario: ScenarioId
    rationale: ThesisClaim


class ThesisValuation(BaseModel):
    method: Literal["two_stage_fcff_dcf"] = "two_stage_fcff_dcf"
    currency: Literal["USD"] = "USD"
    forecast_years: Literal[5] = 5
    applicability: Literal["applicable", "not_applicable"] = Field(
        description="not_applicable for companies outside the v1 valuation scope."
    )
    not_applicable_reason: Text | None = None
    historical_base: list[ThesisFinancialInput] = Field(
        description="Sourced inputs: three fiscal years and balance-sheet bridge."
    )
    assumptions: DcfAssumptionBasis | None
    assumptions_unavailable_reason: Text | None = None
    scenario_choices: list[ScenarioChoice] = Field(
        default_factory=list,
        description="Policy scenarios applied to the base assumptions; empty = base.",
    )
    reference_price: ThesisReferencePrice
    calculated_results: DcfResults
    operating_cases: list[DcfOperatingCase] = Field(
        default_factory=list,
        description="Low/base/high operating cases the model range covers.",
    )
    sensitivity: list[DcfSensitivityPoint] = Field(
        description=(
            "Value per share for each operating case x discount rate x terminal "
            "growth; its min-max is the model range."
        )
    )
    price_implied_view: PriceImpliedView | None
    price_implied_unavailable_reason: Text | None = None
    historical_multiples: list[HistoricalMultiple]
    limitations: list[ThesisClaim] = Field(
        description="Explain incomplete history, omitted sensitivity, and model limits."
    )

    @model_validator(mode="after")
    def explain_missing_assumptions(self) -> Self:
        if (self.assumptions is None) != (
            self.assumptions_unavailable_reason is not None
        ):
            raise ValueError(
                "Explain missing assumptions exactly when assumptions is null."
            )
        if (self.price_implied_view is None) != (
            self.price_implied_unavailable_reason is not None
        ):
            raise ValueError(
                "Explain a missing price-implied view exactly when it is null."
            )
        return self

    @model_validator(mode="after")
    def validate_applicability(self) -> Self:
        if (self.applicability == "not_applicable") != (
            self.not_applicable_reason is not None
        ):
            raise ValueError(
                "Provide not_applicable_reason exactly when not applicable."
            )
        if self.applicability == "not_applicable" and (
            self.assumptions is not None
            or self.scenario_choices
            or self.price_implied_view is not None
            or self.calculated_results.intrinsic_value_per_share.value is not None
        ):
            raise ValueError("A not-applicable valuation must not report DCF values.")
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
        description="Economic effect only; never a predicted price reaction."
    )
    exposure: ThesisExposure
    linked_assumptions: list[ValuationAssumptionId] = Field(
        description="Assumptions the event changes or reveals; empty when none."
    )
    horizon: Text
    evidence_ids: EvidenceIds = Field(min_length=1)


class ThesisRisk(BaseModel):
    observable_risk: Text
    open_question: Text = Field(
        description=(
            "What is unknown about how this risk plays out (timing, likelihood, "
            "terms); missing amounts belong in exposure.undisclosed."
        )
    )
    affected_assumptions: list[ValuationAssumptionId] = Field(min_length=1)
    exposure: ThesisExposure
    reassessment_signals: list[Text] = Field(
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
    unit: Literal["USD", "USD_per_share", "ratio", "shares"]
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
    valuation: PositionReading
    recent_changes: PositionReading
    price_context: PositionReading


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
    valuation: ThesisValuation
    current_catalysts: list[ThesisCatalyst]
    thesis_risks_and_invalidation: ThesisRisksAndInvalidation
    sources_and_evidence: list[ThesisEvidence]

    @model_validator(mode="after")
    def validate_conclusion_matches_applicability(self) -> Self:
        not_applicable = self.valuation.applicability == "not_applicable"
        if not_applicable != (
            self.short_thesis_overview.valuation_conclusion == "not_applicable"
        ):
            raise ValueError(
                "valuation_conclusion is not_applicable exactly when valuation is."
            )
        return self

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
