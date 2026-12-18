"""Normalize SEC Company Facts into sourced Thesis financial inputs.

Policy (versioned by ``NORMALIZER_VERSION``):
- only facts from filings available by ``as_of`` are used;
- each metric tries its concepts in order, per period, because issuers change
  concepts over time;
- for the same period, the most recently filed value wins (restatements);
- annual facts are ~one-year durations from 10-K filings; quarterly facts are
  ~three-month durations;
- revenue and operating income are also kept for up to ``HISTORY_YEARS``
  complete fiscal years (newest first); the valuation sets its low/high
  operating cases from them;
- year-to-date facts run from the fiscal year start to the latest quarter end,
  paired with the same months a year earlier; a metric is marked restated when
  last year's months were later reported at a clearly different value;
- total debt is ``LongTermDebt`` (or its noncurrent + current parts) plus
  short-term borrowings and commercial paper reported at the same date.
Missing facts become null values with a reason; absence is never zero.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from app.domain.schemas.asset_thesis import (
    CompanyFactEvidence,
    FinancialMetric,
    ThesisFinancialInput,
)
from app.domain.schemas.thesis_data import PreparedFinancials
from app.market_data.sec_edgar_provider import archive_base

NORMALIZER_VERSION = "sec-company-facts-v7"
HISTORY_YEARS = 8
_HISTORY_METRICS: tuple[FinancialMetric, ...] = ("revenue", "operating_income")

_ANNUAL_DAYS = range(350, 381)
_QUARTER_DAYS = range(80, 101)
_PERIOD_TOLERANCE = timedelta(days=7)
# The third quarter ends about 92 days before the fiscal year does.
_MAX_QUARTER_AGE = timedelta(days=100)
# Below this, a later filing's value is a small correction, not a new basis.
_RESTATED = 0.02
_EASTERN = ZoneInfo("America/New_York")

_DURATION_CONCEPTS: dict[FinancialMetric, tuple[str, ...]] = {
    "revenue": (
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
    ),
    "operating_income": ("OperatingIncomeLoss",),
    # ProfitLoss includes noncontrolling interests; some issuers (e.g. MA since
    # 2014) report only it.
    "net_income": ("NetIncomeLoss", "ProfitLoss"),
    "income_tax_expense": ("IncomeTaxExpenseBenefit",),
    "income_before_tax": (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",  # noqa: E501
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",  # noqa: E501
    ),
    "depreciation_and_amortization": (
        "DepreciationDepletionAndAmortization",
        "DepreciationAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
    ),
    "capital_expenditures": (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ),
    "net_cash_from_operating_activities": (
        "NetCashProvidedByUsedInOperatingActivities",
    ),
}
_QUARTERLY_METRICS: tuple[FinancialMetric, ...] = (
    "revenue",
    "operating_income",
    "net_income",
)
_YEAR_TO_DATE_METRICS: tuple[FinancialMetric, ...] = (
    "revenue",
    "net_income",
    "eps_diluted",
)
_EPS_UNIT = "USD/shares"
_EPS_CONCEPTS = ("EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted")
_INSTANT_CONCEPTS: dict[FinancialMetric, tuple[str, ...]] = {
    "current_assets": ("AssetsCurrent",),
    "current_liabilities": ("LiabilitiesCurrent",),
    "cash_and_cash_equivalents": (
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ),
}
_OUTPUT_UNITS: dict[FinancialMetric, Literal["shares", "USD_per_share"]] = {
    "shares_outstanding": "shares",
    "eps_diluted": "USD_per_share",
}
_DEBT_TOTAL = "LongTermDebt"
_DEBT_PARTS = ("LongTermDebtNoncurrent", "LongTermDebtCurrent")
_DEBT_SHORT_TERM = ("ShortTermBorrowings", "CommercialPaper")
_SHARE_CONCEPTS = (
    ("dei", "EntityCommonStockSharesOutstanding"),
    ("us-gaap", "CommonStockSharesOutstanding"),
)
_DILUTED_SHARES = "WeightedAverageNumberOfDilutedSharesOutstanding"
# A reported share count older than this (relative to as_of) is stale; MA, for
# example, last tagged its cover-page count in 2010, before a 10-for-1 split.
_SHARE_MAX_AGE = timedelta(days=400)


@dataclass(frozen=True)
class _Fact:
    taxonomy: str
    concept: str
    unit: str
    start: date | None
    end: date
    value: float
    accession: str
    filed: date
    form: str

    @property
    def days(self) -> int | None:
        return None if self.start is None else (self.end - self.start).days + 1


def normalize_company_facts(
    payload: dict[str, Any],
    *,
    cik: str,
    as_of: datetime,
    retrieved_at: datetime,
    available_accessions: set[str] | None,
    latest_periodic_accession: str | None,
) -> PreparedFinancials:
    """Build sourced annual, balance-sheet, and quarterly inputs."""
    as_of_day = as_of.astimezone(_EASTERN).date()

    def allowed(accession: str, filed: date) -> bool:
        if available_accessions is not None:
            return accession in available_accessions
        return filed < as_of_day

    facts = payload.get("facts", {})
    builder = _Builder(facts, cik=cik, retrieved_at=retrieved_at, allowed=allowed)
    gaps: list[str] = []

    annual_revenue = [
        fact
        for concept in _DURATION_CONCEPTS["revenue"]
        for fact in builder.facts("us-gaap", concept, "USD")
        if fact.days in _ANNUAL_DAYS and fact.form.startswith("10-K")
    ]
    all_year_ends = sorted({fact.end for fact in annual_revenue}, reverse=True)
    history_year_ends = _distinct_periods(all_year_ends)[:HISTORY_YEARS]
    fiscal_year_ends = history_year_ends[:3]
    if len(fiscal_year_ends) < 3:
        gaps.append(
            f"Company Facts cover {len(fiscal_year_ends)} complete fiscal years of "
            "revenue; three are targeted."
        )

    annual = [
        builder.duration(metric, end, _ANNUAL_DAYS, annual_only=True)
        for end in fiscal_year_ends
        for metric in _DURATION_CONCEPTS
    ]

    history = [
        builder.duration(metric, end, _ANNUAL_DAYS, annual_only=True)
        for end in history_year_ends
        for metric in _HISTORY_METRICS
    ]

    quarterly = builder.quarterly(gaps, fiscal_year_ends)

    year_to_date = builder.year_to_date(fiscal_year_ends, quarterly)
    annual_eps = (
        builder.span(
            "eps_diluted",
            fiscal_year_ends[0] - timedelta(days=364),
            fiscal_year_ends[0],
        )
        if fiscal_year_ends
        else None
    )

    latest_balance = builder.latest_instant("AssetsCurrent")
    balance_dates = list(fiscal_year_ends)
    if latest_balance is not None and all(
        abs(latest_balance - end) > _PERIOD_TOLERANCE for end in balance_dates
    ):
        balance_dates.insert(0, latest_balance)
    balance_sheet = [
        builder.instant(metric, day)
        for day in balance_dates
        for metric in _INSTANT_CONCEPTS
    ]
    balance_sheet.extend(builder.total_debt(day) for day in balance_dates)
    balance_sheet.append(builder.shares_outstanding(fallback_day=as_of_day))

    for item in [*annual, *balance_sheet, *quarterly]:
        if item.value is None:
            gaps.append(
                f"{item.metric} for period ending {item.period_end}: "
                f"{item.unavailable_reason}"
            )

    return PreparedFinancials(
        normalizer_version=NORMALIZER_VERSION,
        issuer_cik=cik,
        latest_periodic_accession=latest_periodic_accession,
        fiscal_year_ends=fiscal_year_ends,
        annual=annual,
        history=history,
        balance_sheet=balance_sheet,
        quarterly=quarterly,
        year_to_date=year_to_date,
        restated_metrics=builder.restated(year_to_date),
        latest_annual_eps=annual_eps,
        evidence=builder.evidence(),
        reports_us_gaap="us-gaap" in facts,
        reports_usd=bool(annual_revenue),
        gaps=gaps,
    )


def _distinct_periods(ends: list[date]) -> list[date]:
    """Collapse period ends a few days apart (52/53-week years) into one."""
    distinct: list[date] = []
    for end in ends:
        if all(abs(end - kept) > _PERIOD_TOLERANCE for kept in distinct):
            distinct.append(end)
    return distinct


class _Builder:
    def __init__(
        self,
        facts: dict[str, Any],
        *,
        cik: str,
        retrieved_at: datetime,
        allowed: Callable[[str, date], bool],
    ) -> None:
        self._facts = facts
        self._cik = cik
        self._retrieved_at = retrieved_at
        self._allowed = allowed
        self._cited: dict[str, CompanyFactEvidence] = {}

    def facts(self, taxonomy: str, concept: str, unit: str) -> list[_Fact]:
        rows = (
            self._facts.get(taxonomy, {})
            .get(concept, {})
            .get("units", {})
            .get(unit, [])
        )
        parsed: list[_Fact] = []
        for row in rows:
            try:
                fact = _Fact(
                    taxonomy=taxonomy,
                    concept=concept,
                    unit=unit,
                    start=date.fromisoformat(row["start"])
                    if row.get("start")
                    else None,
                    end=date.fromisoformat(row["end"]),
                    value=float(row["val"]),
                    accession=str(row["accn"]),
                    filed=date.fromisoformat(row["filed"]),
                    form=str(row.get("form", "")),
                )
            except (KeyError, TypeError, ValueError):
                continue
            if self._allowed(fact.accession, fact.filed):
                parsed.append(fact)
        return parsed

    def evidence(self) -> list[CompanyFactEvidence]:
        return list(self._cited.values())

    def duration(
        self,
        metric: FinancialMetric,
        end: date,
        days: range,
        *,
        annual_only: bool = False,
    ) -> ThesisFinancialInput:
        for concept in _DURATION_CONCEPTS[metric]:
            candidates = [
                fact
                for fact in self.facts("us-gaap", concept, "USD")
                if fact.days in days
                and abs(fact.end - end) <= _PERIOD_TOLERANCE
                and (not annual_only or fact.form.startswith("10-K"))
            ]
            if candidates:
                return self._input(metric, [_latest_filed(candidates)])
        return _missing(metric, end, "No matching us-gaap duration fact.")

    def quarterly(
        self, gaps: list[str], year_ends: list[date]
    ) -> list[ThesisFinancialInput]:
        quarters = [
            fact
            for concept in _DURATION_CONCEPTS["revenue"]
            for fact in self.facts("us-gaap", concept, "USD")
            if fact.days in _QUARTER_DAYS
        ]
        if not quarters:
            gaps.append("No three-month revenue facts; recent changes unavailable.")
            return []
        latest = max(fact.end for fact in quarters)
        if year_ends and latest < year_ends[0] - _MAX_QUARTER_AGE:
            # JPM last tagged a matching quarterly concept in 2014.
            gaps.append(
                "No recent three-month revenue facts; recent changes unavailable."
            )
            return []
        prior_target = latest - timedelta(days=364)
        prior = [
            fact.end
            for fact in quarters
            if abs(fact.end - prior_target) <= _PERIOD_TOLERANCE
        ]
        ends = [latest, max(prior)] if prior else [latest]
        if not prior:
            gaps.append("No prior-year quarter matches the latest quarter.")
        return [
            self.duration(metric, end, _QUARTER_DAYS)
            for end in ends
            for metric in _QUARTERLY_METRICS
        ]

    def year_to_date(
        self, year_ends: list[date], quarterly: list[ThesisFinancialInput]
    ) -> list[ThesisFinancialInput]:
        """Both periods or nothing: one alone supports no comparison."""
        if len(year_ends) < 2 or not quarterly:
            return []
        latest = max(item.period_end for item in quarterly)
        if latest <= year_ends[0] + _PERIOD_TOLERANCE:
            return []  # The latest quarter closes a year already reported.
        day = timedelta(days=1)
        result: list[ThesisFinancialInput] = []
        for metric in _YEAR_TO_DATE_METRICS:
            current = self.span(metric, year_ends[0] + day, latest)
            prior = self.span(metric, year_ends[1] + day, latest - timedelta(days=364))
            if current is not None and prior is not None:
                result += [current, prior]
        return result

    def restated(self, year_to_date: list[ThesisFinancialInput]) -> list:
        """Metrics whose prior-year months changed basis after first being filed.

        Selling a business removes it from last year's months in the new 10-Q,
        while last year's 10-K total still includes it.
        """
        latest = max((i.period_end for i in year_to_date), default=None)
        result = []
        for item in year_to_date:
            if item.period_end == latest or item.period_start is None:
                continue
            # Same concept only: another revenue tag differs without a restatement.
            used = self._cited[item.evidence_ids[0]]
            values = [
                fact.value
                for fact in self.facts(used.taxonomy, used.concept, used.unit)
                if fact.start == item.period_start and fact.end == item.period_end
            ]
            if any(abs(v - item.value) > _RESTATED * abs(item.value) for v in values):
                result.append(item.metric)
        return result

    def span(
        self, metric: FinancialMetric, start: date, end: date
    ) -> ThesisFinancialInput | None:
        """The latest-filed fact covering start to end, within a few days."""
        eps = metric == "eps_diluted"
        concepts = _EPS_CONCEPTS if eps else _DURATION_CONCEPTS[metric]
        for concept in concepts:
            candidates = [
                fact
                for fact in self.facts("us-gaap", concept, _EPS_UNIT if eps else "USD")
                if fact.start is not None
                and abs(fact.start - start) <= _PERIOD_TOLERANCE
                and abs(fact.end - end) <= _PERIOD_TOLERANCE
            ]
            if candidates:
                return self._input(metric, [_latest_filed(candidates)])
        return None

    def latest_instant(self, concept: str) -> date | None:
        facts = [
            fact for fact in self.facts("us-gaap", concept, "USD") if fact.start is None
        ]
        return max((fact.end for fact in facts), default=None)

    def instant(self, metric: FinancialMetric, day: date) -> ThesisFinancialInput:
        for concept in _INSTANT_CONCEPTS[metric]:
            found = self._instant_fact("us-gaap", concept, "USD", day)
            if found is not None:
                return self._input(metric, [found])
        return _missing(metric, day, "No matching us-gaap instant fact.")

    def total_debt(self, day: date) -> ThesisFinancialInput:
        total = self._instant_fact("us-gaap", _DEBT_TOTAL, "USD", day)
        parts = (
            [total]
            if total is not None
            else [
                fact
                for concept in _DEBT_PARTS
                if (fact := self._instant_fact("us-gaap", concept, "USD", day))
            ]
        )
        if not parts:
            return _missing(
                "total_debt",
                day,
                "No long-term debt facts reported; this does not establish zero debt.",
            )
        parts.extend(
            fact
            for concept in _DEBT_SHORT_TERM
            if (fact := self._instant_fact("us-gaap", concept, "USD", day))
        )
        return self._input("total_debt", parts)

    def shares_outstanding(self, *, fallback_day: date) -> ThesisFinancialInput:
        """Recent reported shares (summing share classes), else diluted average."""
        for taxonomy, concept in _SHARE_CONCEPTS:
            facts = [
                fact
                for fact in self.facts(taxonomy, concept, "shares")
                if fact.start is None and fallback_day - fact.end <= _SHARE_MAX_AGE
            ]
            if facts:
                latest_day = max(fact.end for fact in facts)
                accession = _latest_filed(
                    [fact for fact in facts if fact.end == latest_day]
                ).accession
                # Multi-class issuers report one count per class in a filing.
                classes = {
                    fact.value: fact
                    for fact in facts
                    if fact.end == latest_day and fact.accession == accession
                }
                return self._input("shares_outstanding", list(classes.values()))
        diluted = [
            fact
            for fact in self.facts("us-gaap", _DILUTED_SHARES, "shares")
            if fact.days in _QUARTER_DAYS and fallback_day - fact.end <= _SHARE_MAX_AGE
        ]
        if diluted:
            latest_day = max(fact.end for fact in diluted)
            return self._input(
                "shares_outstanding",
                [_latest_filed([f for f in diluted if f.end == latest_day])],
            )
        return _missing(
            "shares_outstanding",
            fallback_day,
            "No recent shares outstanding or diluted share count fact.",
        )

    def _instant_fact(
        self, taxonomy: str, concept: str, unit: str, day: date
    ) -> _Fact | None:
        candidates = [
            fact
            for fact in self.facts(taxonomy, concept, unit)
            if fact.start is None and abs(fact.end - day) <= _PERIOD_TOLERANCE
        ]
        if not candidates:
            return None
        exact = [fact for fact in candidates if fact.end == day]
        return _latest_filed(exact or candidates)

    def _input(
        self, metric: FinancialMetric, facts: Iterable[_Fact]
    ) -> ThesisFinancialInput:
        facts = list(facts)
        records = [self._cite(fact) for fact in facts]
        first = facts[0]
        return ThesisFinancialInput(
            metric=metric,
            value=sum(fact.value for fact in facts),
            period_start=first.start,
            period_end=first.end,
            unit=_OUTPUT_UNITS.get(metric, "USD"),
            evidence_ids=[record.evidence_id for record in records],
        )

    def _cite(self, fact: _Fact) -> CompanyFactEvidence:
        evidence_id = (
            f"sec-fact:{self._cik}:{fact.taxonomy}:{fact.concept}:{fact.unit}:"
            f"{fact.start.isoformat() if fact.start else 'instant'}:"
            f"{fact.end.isoformat()}:{fact.accession}"
        )
        record = self._cited.get(evidence_id)
        if record is None:
            record = CompanyFactEvidence(
                evidence_id=evidence_id,
                url=f"{archive_base(self._cik, fact.accession)}/",
                retrieved_at=self._retrieved_at,
                accession_number=fact.accession,
                filed_on=fact.filed,
                taxonomy=fact.taxonomy,
                concept=fact.concept,
                unit=fact.unit,
                period_start=fact.start,
                period_end=fact.end,
                value=fact.value,
            )
            self._cited[evidence_id] = record
        return record


def _latest_filed(facts: list[_Fact]) -> _Fact:
    return max(facts, key=lambda fact: (fact.filed, fact.accession))


def _missing(metric: FinancialMetric, day: date, reason: str) -> ThesisFinancialInput:
    return ThesisFinancialInput(
        metric=metric,
        value=None,
        unavailable_reason=reason,
        period_end=day,
        unit="shares" if metric == "shares_outstanding" else "USD",
        evidence_ids=[],
    )
