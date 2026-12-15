"""Data readiness: coverage, gaps, and v1 valuation eligibility, all in code.

Eligibility policy (``ELIGIBILITY_POLICY_VERSION``): the v1 FCFF DCF applies to
US-GAAP, USD-reporting nonfinancial companies with three complete fiscal years,
positive operating income, and positive free cash flow in the latest year.
SEC SIC division H (6000–6799: finance, insurance, real estate, including banks
and REITs) is excluded. Ineligible companies still get the rest of the thesis.
"""

from app.agents.asset_thesis.rag.corpus_selector import CorpusSelection
from app.agents.asset_thesis.state import PreparedThesisData
from app.domain.schemas.asset_thesis import CorpusCoverage, ThesisDataCoverage
from app.domain.schemas.market_expectations import PreparedExpectations
from app.domain.schemas.thesis_data import (
    PreparedFilingCorpus,
    PreparedFinancials,
    PreparedMarketData,
    SecEntity,
)

ELIGIBILITY_POLICY_VERSION = "thesis-eligibility-v1"
_FINANCIAL_SIC = range(6000, 6800)
_REQUIRED_YEARS = 3


def build_prepared_data(
    *,
    entity: SecEntity,
    selection: CorpusSelection,
    financials: PreparedFinancials | None,
    market: PreparedMarketData | None,
    expectations: PreparedExpectations | None = None,
) -> PreparedThesisData:
    corpus = _corpus_reference(entity, selection)
    eligibility_reason = ineligibility_reason(entity, financials)
    gaps = [
        *selection.gaps,
        *(financials.gaps if financials else ["Company Facts are unavailable."]),
        *(market.gaps if market else ["Market data is unavailable."]),
        *(
            f"Expectations: {gap}"
            for gap in (expectations.gaps if expectations else [])
        ),
    ]
    return PreparedThesisData(
        entity=entity,
        filings_index=corpus,
        financials=financials,
        market_data=market,
        expectations=expectations,
        coverage=_coverage(selection, financials, market, gaps),
        data_gaps=gaps,
        valuation_eligibility="eligible"
        if eligibility_reason is None
        else "not_eligible",
        ineligibility_reason=eligibility_reason,
    )


def ineligibility_reason(
    entity: SecEntity, financials: PreparedFinancials | None
) -> str | None:
    """Why the v1 valuation model does not apply, or None when it does."""
    if entity.sic is not None and entity.sic.isdigit():
        if int(entity.sic) in _FINANCIAL_SIC:
            label = entity.sic_description or "financial or real-estate company"
            return (
                f"SIC {entity.sic} ({label}) is outside the v1 FCFF DCF scope for "
                "nonfinancial companies."
            )
    if financials is None:
        return "SEC Company Facts are unavailable, so the model inputs are missing."
    if not financials.reports_us_gaap or not financials.reports_usd:
        return "The company does not report US-GAAP revenue facts in USD."
    if len(financials.fiscal_year_ends) < _REQUIRED_YEARS:
        return (
            f"Only {len(financials.fiscal_year_ends)} complete fiscal years are "
            f"available; the model needs {_REQUIRED_YEARS}."
        )
    latest_end = financials.fiscal_year_ends[0]
    latest = {
        item.metric: item.value
        for item in financials.annual
        if item.period_end == latest_end
    }
    operating_income = latest.get("operating_income")
    if operating_income is None:
        return "Operating income for the latest fiscal year is unavailable."
    if operating_income <= 0:
        return (
            "The latest fiscal year has an operating loss; v1 values only "
            "profitable companies."
        )
    cash_from_operations = latest.get("net_cash_from_operating_activities")
    capex = latest.get("capital_expenditures")
    if cash_from_operations is None or capex is None:
        return "Free cash flow for the latest fiscal year cannot be established."
    if cash_from_operations - capex <= 0:
        return "Free cash flow in the latest fiscal year is not positive."
    return None


def _corpus_reference(
    entity: SecEntity, selection: CorpusSelection
) -> PreparedFilingCorpus | None:
    manifest = selection.manifest
    if manifest is None or manifest.status != "ready" or manifest.index_version is None:
        return None
    accessions = [
        accession
        for accession in [
            selection.latest_10k,
            selection.subsequent_10q,
            *selection.recent_8k,
        ]
        if accession is not None
    ]
    return PreparedFilingCorpus(
        corpus_id=manifest.corpus_id,
        index_version=manifest.index_version,
        issuer_cik=entity.cik,
        accession_numbers=accessions,
    )


def _coverage(
    selection: CorpusSelection,
    financials: PreparedFinancials | None,
    market: PreparedMarketData | None,
    gaps: list[str],
) -> ThesisDataCoverage:
    indexed = selection.manifest is not None and selection.manifest.status == "ready"

    def filing(
        accession: str | None, label: str, absent: CorpusCoverage
    ) -> CorpusCoverage:
        if accession is None:
            return absent
        if not indexed:
            return CorpusCoverage(
                status="unavailable",
                explanation=f"{label} {accession} was selected but not indexed.",
                evidence_ids=[],
            )
        return CorpusCoverage(
            status="complete",
            explanation=f"{label} {accession} is indexed.",
            evidence_ids=[],
        )

    latest_10k = filing(
        selection.latest_10k,
        "10-K",
        CorpusCoverage(
            status="unavailable",
            explanation="No 10-K is available by as_of.",
            evidence_ids=[],
        ),
    )
    subsequent_10q = filing(
        selection.subsequent_10q,
        "10-Q",
        CorpusCoverage(
            status="not_applicable",
            explanation="No 10-Q was filed after the latest 10-K by as_of.",
            evidence_ids=[],
        ),
    )
    if selection.recent_8k and not indexed:
        recent = CorpusCoverage(
            status="unavailable",
            explanation="Recent 8-Ks were selected but not indexed.",
            evidence_ids=[],
        )
    else:
        recent = CorpusCoverage(
            status="complete",
            explanation=(
                f"{len(selection.recent_8k)} 8-K filings and {selection.exhibits} "
                "HTML exhibits from the 90 days before as_of."
            ),
            evidence_ids=[],
        )

    if financials is None:
        facts = CorpusCoverage(
            status="unavailable",
            explanation="SEC Company Facts are unavailable.",
            evidence_ids=[],
        )
    else:
        facts = CorpusCoverage(
            status="partial" if financials.gaps else "complete",
            explanation=(
                f"{len(financials.fiscal_year_ends)} complete fiscal years; "
                f"{len(financials.gaps)} missing items."
            ),
            evidence_ids=[],
        )

    if market is None or market.quote is None:
        price = CorpusCoverage(
            status="unavailable",
            explanation="No market price is available for as_of.",
            evidence_ids=[],
        )
    else:
        price = CorpusCoverage(
            status="partial" if market.gaps else "complete",
            explanation=(
                f"{market.provider} {market.quote.basis.replace('_', ' ')} price at "
                f"{market.quote.price_as_of.isoformat()}."
            ),
            evidence_ids=[market.quote.evidence.evidence_id],
        )

    return ThesisDataCoverage(
        latest_10k=latest_10k,
        subsequent_10q=subsequent_10q,
        recent_8k_and_html_exhibits=recent,
        company_facts=facts,
        market_price=price,
        complete_financial_years=[
            end.year for end in (financials.fiscal_year_ends if financials else [])
        ],
        limitations=gaps,
    )
