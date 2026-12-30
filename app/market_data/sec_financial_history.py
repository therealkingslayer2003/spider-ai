"""Build a comparable multi-period history from SEC Company Facts.

Policy (versioned by ``HISTORY_VERSION``):
- only facts from filings available by ``as_of``; the latest filing wins;
- each metric uses the one concept that covers its newest period, so a series
  never switches between gross and net revenue;
- a quarter is reported directly, or derived from two spans that share a start
  (year minus nine months). Both spans come from the same basis: the shorter one
  is read as it stood when the longer one was filed;
- when a later filing changes an already reported period by more than
  ``_RESTATED``, everything filed before it is on the old basis, and no growth
  rate is computed across the two;
- companies that tag no operating income are read on pre-tax income.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.schemas.economic_data import (
    FinancialHistory,
    PeriodFigure,
    ProfitMeasure,
    Span,
)
from app.market_data.sec_fact_reader import CompanyFactReader, SecFact, latest_filed

HISTORY_VERSION = "financial-history-v3"
_EASTERN = ZoneInfo("America/New_York")
_YEAR = range(350, 381)
_QUARTER = range(80, 101)
_WEEK = timedelta(days=7)
_RESTATED = 0.02
_ROUNDED = 0.005
_SAME_CHANGE = timedelta(days=200)
_YEARS = 5
_QUARTERS = 9
_SHARES = "shares"
_PER_SHARE = "USD/shares"

_DURATIONS: dict[str, tuple[str, ...]] = {
    "revenue": (
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
    ),
    "gross_profit": ("GrossProfit",),
    "operating_income": ("OperatingIncomeLoss",),
    "pre_tax_income": (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",  # noqa: E501
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",  # noqa: E501
    ),
    "net_income": ("NetIncomeLoss", "ProfitLoss"),
    "net_income_all_owners": ("ProfitLoss", "NetIncomeLoss"),
    "income_tax": ("IncomeTaxExpenseBenefit",),
    "continuing_income": ("IncomeLossFromContinuingOperations",),
    "restructuring_and_impairment": ("RestructuringSettlementAndImpairmentProvisions",),
    "restructuring": ("RestructuringCharges",),
    "goodwill_impairment": ("GoodwillImpairmentLoss",),
    "asset_impairment": ("AssetImpairmentCharges",),
    "litigation": ("LitigationSettlementExpense",),
    "research_and_development": ("ResearchAndDevelopmentExpense",),
    "marketing": ("SellingAndMarketingExpense", "MarketingExpense"),
    "operating_cash_flow": ("NetCashProvidedByUsedInOperatingActivities",),
    "capital_spending": (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ),
    "dividends": ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock"),
    "buybacks": ("PaymentsForRepurchaseOfCommonStock",),
    "acquisitions": ("PaymentsToAcquireBusinessesNetOfCashAcquired",),
    "business_sales": (
        "ProceedsFromDivestitureOfBusinessesNetOfCashDivested",
        "ProceedsFromDivestitureOfBusinesses",
    ),
    # A sold business's investing cash, where its sale price usually sits.
    "sold_business_investing": (
        "CashProvidedByUsedInInvestingActivitiesDiscontinuedOperations",
    ),
    "debt_raised": (
        "ProceedsFromDebtNetOfIssuanceCosts",
        "ProceedsFromIssuanceOfLongTermDebt",
        "ProceedsFromIssuanceOfSeniorLongTermDebt",
        "ProceedsFromConvertibleDebt",
    ),
    "debt_repaid": (
        "RepaymentsOfDebt",
        "RepaymentsOfLongTermDebt",
        "RepaymentsOfConvertibleDebt",
        "RepaymentsOfSeniorDebt",
    ),
}
_PER_SHARE_METRICS = {
    "eps_diluted": ("EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"),
    "continuing_eps": ("IncomeLossFromContinuingOperationsPerDilutedShare",),
}
_SHARE_METRICS = {
    "diluted_shares": ("WeightedAverageNumberOfDilutedSharesOutstanding",),
}
_INSTANTS: dict[str, tuple[str, ...]] = {
    "cash": (
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ),
    "long_term_debt": (
        "LongTermDebt",
        "LongTermDebtNoncurrent",
        "LongTermDebtAndCapitalLeaseObligations",
        "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
    ),
    "debt_due_within_year": (
        "DebtCurrent",
        "ShortTermBorrowings",
        "LongTermDebtCurrent",
    ),
    "short_term_investments": (
        "ShortTermInvestments",
        "MarketableSecuritiesCurrent",
        "DebtSecuritiesCurrent",
        "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
    ),
    "inventory": ("InventoryNet",),
}
# Averages and per-share amounts do not add up across quarters.
_NOT_ADDITIVE = {*_PER_SHARE_METRICS, *_SHARE_METRICS}
# A restatement moves these; a corrected share count or tax line says nothing.
_BASIS_METRICS = ("revenue", "operating_income", "pre_tax_income")


@dataclass(frozen=True)
class _Spans:
    """One metric's facts: every filed version per (start, end)."""

    versions: dict[tuple[date, date], list[SecFact]]

    def best(
        self, key: tuple[date, date], filed_by: date | None = None
    ) -> SecFact | None:
        found = [
            f
            for f in self.versions.get(key, [])
            if filed_by is None or f.filed <= filed_by
        ]
        if not found:
            return None
        latest = latest_filed(found)
        # A later filing may repeat the figure rounded ("$12.3 billion").
        same = [
            f for f in found if abs(f.value - latest.value) <= _ROUNDED * abs(f.value)
        ]
        return max(same, key=lambda f: (_digits(f.value), f.filed, f.accession))


def _digits(value: float) -> int:
    return len(f"{abs(value):.4f}".rstrip("0").rstrip(".").rstrip("0"))


def build_financial_history(
    payload: dict[str, Any],
    *,
    cik: str,
    as_of: datetime,
    retrieved_at: datetime,
    available_accessions: set[str] | None,
    latest_accession: str | None,
) -> FinancialHistory:
    as_of_day = as_of.astimezone(_EASTERN).date()

    def allowed(accession: str, filed: date) -> bool:
        if available_accessions is not None:
            return accession in available_accessions
        return filed < as_of_day

    reader = CompanyFactReader(
        payload.get("facts", {}), cik=cik, retrieved_at=retrieved_at, allowed=allowed
    )
    gaps: list[str] = []
    spans = {
        metric: _spans(reader, concepts, unit)
        for group, unit in (
            (_DURATIONS, "USD"),
            (_PER_SHARE_METRICS, _PER_SHARE),
            (_SHARE_METRICS, _SHARES),
        )
        for metric, concepts in group.items()
    }
    revenue = spans["revenue"].versions
    year_ends = _ends(revenue, _YEAR)[:_YEARS]
    quarter_ends = _ends(revenue, _QUARTER)
    latest_quarter = max([*quarter_ends[:1], *year_ends[:1]], default=None)
    if latest_quarter is None:
        gaps.append("No revenue facts are available from the SEC.")

    figures: list[PeriodFigure] = []
    for metric, table in spans.items():
        cut = _restated_on(table) if metric not in _NOT_ADDITIVE else None
        figures += _years(reader, metric, table, year_ends, cut)
        figures += _quarters(reader, metric, table, latest_quarter, cut)
        figures += _year_to_date(reader, metric, table, year_ends, latest_quarter, cut)
    for metric, concepts in _INSTANTS.items():
        figures += _instants(reader, metric, concepts, [latest_quarter, *year_ends])

    measure: ProfitMeasure = "operating_income"
    if not any(
        f.metric == "operating_income"
        and latest_quarter is not None
        and abs(f.end - latest_quarter) <= _WEEK
        for f in figures
    ):
        measure = "pre_tax_income"
        gaps.append(
            "The company does not report operating income; profit means income "
            "before tax."
        )
        figures += _pre_tax(figures)
    cited = {e for f in figures for e in f.evidence_ids}
    return FinancialHistory(
        version=HISTORY_VERSION,
        issuer_cik=cik,
        latest_accession=latest_accession,
        profit_measure=measure,
        year_ends=year_ends,
        latest_quarter_end=latest_quarter,
        figures=figures,
        evidence=[r for r in reader.evidence() if r.evidence_id in cited],
        gaps=gaps,
    )


def _spans(reader: CompanyFactReader, concepts: Iterable[str], unit: str) -> _Spans:
    """The concept that reaches the newest period; ties go to the first listed."""
    best: list[SecFact] = []
    for concept in concepts:
        facts = [f for f in reader.facts("us-gaap", concept, unit) if f.start]
        if facts and (not best or max(f.end for f in facts) > max(f.end for f in best)):
            best = facts
    versions: dict[tuple[date, date], list[SecFact]] = {}
    for fact in best:
        assert fact.start is not None
        versions.setdefault((fact.start, fact.end), []).append(fact)
    return _Spans(versions)


def _length(key: tuple[date, date]) -> int:
    return (key[1] - key[0]).days + 1


def _ends(versions: dict[tuple[date, date], list[SecFact]], days: range) -> list[date]:
    ends: list[date] = []
    for end in sorted({k[1] for k in versions if _length(k) in days}, reverse=True):
        if all(abs(end - kept) > _WEEK for kept in ends):
            ends.append(end)
    return ends


def _restated_on(table: _Spans) -> date | None:
    """When filings began moving already reported periods to the current basis.

    One sale restates the prior-year quarter in each of the next reports, so
    restatements less than about a year apart are one change of basis.
    """
    dates = []
    for facts in table.versions.values():
        ordered = sorted(facts, key=lambda f: (f.filed, f.accession))
        for before, after in zip(ordered, ordered[1:], strict=False):
            if abs(after.value - before.value) > _RESTATED * abs(before.value):
                dates.append(after.filed)
    first = max(dates, default=None)
    for day in sorted(dates, reverse=True):
        if first is not None and first - day <= _SAME_CHANGE:
            first = day
    return first


def _figure(
    reader: CompanyFactReader,
    metric: str,
    span: Span,
    fact: SecFact,
    cut: date | None,
    *,
    minus: SecFact | None = None,
) -> PeriodFigure:
    facts = [fact] if minus is None else [fact, minus]
    start = fact.start if minus is None else minus.end + timedelta(days=1)
    return PeriodFigure(
        metric=metric,
        span=span,
        start=start,
        end=fact.end,
        value=fact.value - (minus.value if minus else 0),
        derived=minus is not None,
        old_basis=cut is not None and fact.filed < cut,
        evidence_ids=[reader.cite(f).evidence_id for f in facts],
    )


def _years(reader, metric, table: _Spans, year_ends, cut) -> list[PeriodFigure]:
    result = []
    for end in year_ends:
        key = next(
            (
                k
                for k in table.versions
                if _length(k) in _YEAR and abs(k[1] - end) <= _WEEK
            ),
            None,
        )
        fact = table.best(key) if key else None
        if fact:
            result.append(_figure(reader, metric, "year", fact, cut))
    return result


def _quarters(reader, metric, table: _Spans, latest, cut) -> list[PeriodFigure]:
    if latest is None:
        return []
    found: dict[date, PeriodFigure] = {}
    for key in table.versions:
        if _length(key) in _QUARTER:
            fact = table.best(key)
            if fact:
                found[key[1]] = _figure(reader, metric, "quarter", fact, cut)
    if metric not in _NOT_ADDITIVE:
        for start, end in table.versions:
            if any(abs(end - have) <= _WEEK for have in found):
                continue
            for other_start, other_end in table.versions:
                if abs(other_start - start) > _WEEK:
                    continue
                if (end - other_end).days not in _QUARTER:
                    continue
                longer = table.best((start, end))
                shorter = (
                    table.best((other_start, other_end), filed_by=longer.filed)
                    if longer
                    else None
                )
                if longer and shorter:
                    found[end] = _figure(
                        reader, metric, "quarter", longer, cut, minus=shorter
                    )
                    break
    oldest = latest - timedelta(days=92 * _QUARTERS)
    return [f for end, f in sorted(found.items(), reverse=True) if end > oldest]


def _year_to_date(
    reader, metric, table: _Spans, year_ends, latest, cut
) -> list[PeriodFigure]:
    """The current year's months and the same months a year earlier."""
    if not year_ends or latest is None or latest <= year_ends[0] + _WEEK:
        return []
    start = year_ends[0] + timedelta(days=1)
    result = []
    year = timedelta(days=364)
    for wanted in ((start, latest), (start - year, latest - year)):
        key = next(
            (
                k
                for k in table.versions
                if abs(k[0] - wanted[0]) <= _WEEK and abs(k[1] - wanted[1]) <= _WEEK
            ),
            None,
        )
        fact = table.best(key) if key else None
        if fact:
            result.append(_figure(reader, metric, "year_to_date", fact, cut))
    return result


def _instants(reader, metric, concepts, days) -> list[PeriodFigure]:
    result: list[PeriodFigure] = []
    for day in dict.fromkeys(d for d in days if d is not None):
        for concept in concepts:
            facts = [
                f
                for f in reader.facts("us-gaap", concept, "USD")
                if f.start is None and abs(f.end - day) <= _WEEK
            ]
            if facts:
                result.append(
                    _figure(reader, metric, "instant", latest_filed(facts), None)
                )
                break
    return result


def _pre_tax(figures: list[PeriodFigure]) -> list[PeriodFigure]:
    """Net income plus tax, where income before tax itself is not tagged."""
    have = {(f.span, f.end) for f in figures if f.metric == "pre_tax_income"}
    tax = {(f.span, f.start, f.end): f for f in figures if f.metric == "income_tax"}
    result = []
    for income in figures:
        if income.metric != "net_income_all_owners":
            continue
        paid = tax.get((income.span, income.start, income.end))
        if paid is None or (income.span, income.end) in have:
            continue
        result.append(
            income.model_copy(
                update={
                    "metric": "pre_tax_income",
                    "value": income.value + paid.value,
                    "derived": True,
                    "evidence_ids": [*income.evidence_ids, *paid.evidence_ids],
                }
            )
        )
    return result
