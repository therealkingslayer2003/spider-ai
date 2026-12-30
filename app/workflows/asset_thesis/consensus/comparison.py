"""Like-for-like comparisons for each consensus item, all in code.

A quarter cannot be compared with a full-year consensus. The useful question is
how much the rest of the year must grow to reach it:

    needed growth = (consensus - reported so far) / (last year - the same months
                    of last year) - 1

The model judges whether that growth is likely; it never makes the comparison.
Analysts already know the results so far, so "ahead" does not mean consensus is
wrong; it means consensus assumes a slowdown, and the model judges whether that is
likely.
GAAP EPS is compared only with a GAAP consensus, adjusted only with adjusted.
When the two growth rates are too far apart to measure the same thing (a business
was sold, a one-off gain or loss), code gives the numbers but no verdict.

When EPS is adjusted and only the last quarter is open, analysts' own
figures give the months already reported on their basis: their full year minus their
last quarter, for this year and last.
"""

import re
from datetime import date

from app.domain.schemas.asset_thesis import (
    ConsensusFigure,
    EpsBasis,
    GuidanceItem,
    StanceComparison,
    StanceItemId,
    ThesisFinancialInput,
)
from app.workflows.asset_thesis.state import PreparedThesisData

_EPS_BASIS_TOLERANCE = 0.02
# Beyond this distance from the analysts' range, a change of basis is likelier
# than a change of pace.
_MAX_GAP = {"revenue": 0.15, "eps_diluted": 0.40}
_MAX_GROWTH = 3.0


def consensus_eps_basis(
    prepared: PreparedThesisData, provider_year_ago: float | None
) -> EpsBasis | None:
    """GAAP when the provider's prior-year EPS equals the reported one."""
    financials = prepared.financials
    reported = financials.latest_annual_eps if financials else None
    if reported is None or not reported.value or not provider_year_ago:
        return None
    gap = abs(provider_year_ago / reported.value - 1)
    return "gaap" if gap <= _EPS_BASIS_TOLERANCE else "adjusted"


def compare_items(
    prepared: PreparedThesisData,
    figures: list[ConsensusFigure],
    guidance: list[GuidanceItem],
    *,
    guidance_tolerance: float,
) -> dict[StanceItemId, StanceComparison]:
    return {
        figure.item: _compare(prepared, figure, guidance, guidance_tolerance)
        for figure in figures
    }


def _compare(
    prepared: PreparedThesisData,
    figure: ConsensusFigure,
    guidance: list[GuidanceItem],
    tolerance: float,
) -> StanceComparison:
    result = _pace(prepared, figure)
    if result.pace is None:
        result = _implied_pace(prepared, figure) or result
    item = matching_guidance(figure, guidance)
    if item is None or item.vs_consensus is None:
        return result
    return result.model_copy(
        update={
            "guidance_vs_consensus": item.vs_consensus,
            "guidance_reading": _guidance_reading(item, tolerance),
            "evidence_ids": list(
                dict.fromkeys([*result.evidence_ids, *item.evidence_ids])
            ),
        }
    )


def matching_guidance(
    figure: ConsensusFigure, guidance: list[GuidanceItem]
) -> GuidanceItem | None:
    """Company guidance already compared with this figure."""
    metric = figure.item.split("_")[0]
    return next(
        (
            g
            for g in guidance
            if g.metric == metric
            and g.fiscal_year == figure.fiscal_year
            and g.vs_consensus is not None
        ),
        None,
    )


def _guidance_reading(item: GuidanceItem, tolerance: float):
    gap = item.vs_consensus or 0.0
    if gap > tolerance:
        return "above"
    if gap < -tolerance:
        # "At least $22" below consensus does not say the result will be below.
        return "below" if item.high is not None else None
    return "in_line"


def _pace(prepared: PreparedThesisData, figure: ConsensusFigure) -> StanceComparison:
    def missing(reason: str) -> StanceComparison:
        return StanceComparison(pace_unavailable_reason=reason)

    financials = prepared.financials
    if financials is None or not financials.fiscal_year_ends:
        return missing("SEC Company Facts are unavailable.")
    latest_end = financials.fiscal_year_ends[0]
    if figure.item.endswith("next_year"):
        return missing(f"No part of FY{figure.fiscal_year} is reported yet.")
    metric = "revenue" if figure.item.startswith("revenue") else "eps_diluted"
    if metric == "eps_diluted" and figure.eps_basis != "gaap":
        return missing(
            "Analysts forecast adjusted EPS, which reported (GAAP) EPS does not match."
            if figure.eps_basis == "adjusted"
            else "It is not known whether analysts forecast reported or adjusted EPS."
        )
    periods = sorted(
        (i for i in financials.year_to_date if i.metric == metric),
        key=lambda i: i.period_end,
        reverse=True,
    )
    if len(periods) != 2:
        newest = max((i.period_end for i in financials.quarterly), default=None)
        if newest is None or newest > latest_end:
            return missing("No matching year-to-date figures were found in SEC data.")
        return missing(f"No quarter of FY{figure.fiscal_year} is reported yet.")
    current, prior = periods
    full_year = (
        next(
            (
                i
                for i in financials.annual
                if i.metric == "revenue" and i.period_end == latest_end
            ),
            None,
        )
        if metric == "revenue"
        else financials.latest_annual_eps
    )
    values = (current.value, prior.value, full_year.value if full_year else None)
    if any(value is None for value in values):
        return missing("A reported figure for the comparison is unavailable.")
    done, done_prior, year_prior = values
    rest_prior = year_prior - done_prior
    if done_prior <= 0 or rest_prior <= 0:
        return missing("Last year's figure is zero or negative, so growth has no base.")

    def needed(total: float) -> float:
        return (total - done) / rest_prior - 1

    reported = done / done_prior - 1
    if metric in financials.restated_metrics:
        return StanceComparison(
            months_reported=_months(current),
            reported_growth=reported,
            pace_unavailable_reason=(
                "The company restated last year's months, for example after selling "
                "a business, so last year's total and growth against it are on a "
                "different basis."
            ),
            evidence_ids=[*current.evidence_ids, *prior.evidence_ids],
        )
    low, high = needed(figure.low), needed(figure.high)
    if abs(reported) > _MAX_GROWTH or low < -1:
        return missing(
            "Last year's figure is too small, or a one-off item too large, for growth "
            "rates to be meaningful."
        )
    gap = max(reported - high, low - reported, 0.0)
    same_basis = gap <= _MAX_GAP[metric]
    return StanceComparison(
        months_reported=_months(current),
        reported_growth=reported,
        needed_growth=needed(figure.average),
        needed_growth_low=low,
        needed_growth_high=high,
        pace=None
        if not same_basis
        else "ahead"
        if reported > high
        else "behind"
        if reported < low
        else "on_pace",
        pace_unavailable_reason=None
        if same_basis
        else "The growth so far and the growth still needed are far apart; analysts "
        "may be forecasting a different measure, for example after a business was "
        "sold or without a one-off item.",
        evidence_ids=list(
            dict.fromkeys(
                [
                    *current.evidence_ids,
                    *prior.evidence_ids,
                    *(full_year.evidence_ids if full_year else []),
                    *figure.evidence_ids,
                ]
            )
        ),
    )


def _implied_pace(
    prepared: PreparedThesisData, figure: ConsensusFigure
) -> StanceComparison | None:
    financials, expectations = prepared.financials, prepared.expectations
    if (
        financials is None
        or expectations is None
        or figure.item != "eps_current_year"
        or figure.eps_basis != "adjusted"
        # After selling a business, the full year and the quarter may not cover the
        # same operations, on the analysts' basis either.
        or financials.restated_metrics
    ):
        return None
    reported = {
        metric: sorted(
            (i for i in financials.year_to_date if i.metric == metric),
            key=lambda i: i.period_end,
            reverse=True,
        )
        for metric in ("revenue", "eps_diluted")
    }
    if not reported["revenue"] or _months(reported["revenue"][0]) != 9:
        return None  # Only then is the current quarter all that is left.
    metric = figure.item.split("_")[0]
    estimates = {e.period: e for e in expectations.estimates if e.metric == metric}
    year, quarter = estimates.get("current_year"), estimates.get("current_quarter")
    if year is None or quarter is None or not year.year_ago or not quarter.year_ago:
        return None
    done, done_prior = year.average - quarter.average, year.year_ago - quarter.year_ago
    if done_prior <= 0 or quarter.year_ago <= 0:
        return None
    growth = done / done_prior - 1
    low, high = (value / quarter.year_ago - 1 for value in (quarter.low, quarter.high))
    if abs(growth) > _MAX_GROWTH or low < -1:
        return None
    gaap = reported["eps_diluted"] if metric == "eps" else []
    gaap_growth = None
    if len(gaap) == 2 and gaap[0].value is not None and (gaap[1].value or 0) > 0:
        gaap_growth = gaap[0].value / gaap[1].value - 1
    return StanceComparison(
        method="implied_by_estimates",
        months_reported=9,
        reported_growth=growth,
        needed_growth=quarter.average / quarter.year_ago - 1,
        needed_growth_low=low,
        needed_growth_high=high,
        pace="ahead" if growth > high else "behind" if growth < low else "on_pace",
        gaap_eps_growth=gaap_growth,
        evidence_ids=list(
            dict.fromkeys(
                [
                    *(
                        e
                        for i in gaap
                        if gaap_growth is not None
                        for e in i.evidence_ids
                    ),
                    *figure.evidence_ids,
                ]
            )
        ),
    )


def _months(item: ThesisFinancialInput) -> int:
    start: date = item.period_start or item.period_end
    return round(((item.period_end - start).days + 1) / 30.4)


_PACE_WORDS = {
    "ahead": "faster than even the highest estimate needs: only a slowdown brings "
    "the result down to the consensus, and without one it comes in above",
    "on_pace": "within the range the estimates need",
    "behind": "slower than even the lowest estimate needs: only a speed-up brings "
    "the result up to the consensus, and without one it comes in below",
}


NO_COMPARISON = "No like-for-like:"
ADJUSTED_EPS = (
    "This is adjusted EPS: it leaves out one-off items such as settlements, "
    "impairments and restructuring charges, so those do not move it."
)
_ONE_OFF = re.compile(
    r"\b(charges?|impairments?|write-?(?:downs?|offs?)|settlements?|"
    r"legal (?:provisions?|accruals?)|gains? on (?:the )?sale)\b",
    re.IGNORECASE,
)


def is_one_off(text: str) -> bool:
    """A recorded one-off item, which adjusted EPS leaves out."""
    return _ONE_OFF.search(text) is not None


def describe(
    comparison: StanceComparison, figure: ConsensusFigure | None = None
) -> list[str]:
    """Plain sentences about the comparison; the numbers are already computed."""
    lines = reading_notes(comparison, figure)
    if comparison.needed_growth is not None:
        lines.append(pace_line(comparison))
    if (guidance := guidance_line(comparison)) is not None:
        lines.append(guidance)
    return lines


def reading_notes(
    comparison: StanceComparison, figure: ConsensusFigure | None = None
) -> list[str]:
    """How to read the figure. Never cited: a cited line is copied as a fact."""
    lines = []
    if figure is not None and figure.eps_basis == "adjusted":
        lines.append(ADJUSTED_EPS)
    if (
        comparison.needed_growth is None
        and comparison.pace_unavailable_reason
        and not (figure is not None and figure.item.endswith("next_year"))
    ):
        so_far = (
            f" Over the first {comparison.months_reported} months it showed "
            f"{_change(comparison.reported_growth)} against the same, restated months."
            if comparison.reported_growth is not None
            else ""
        )
        lines.append(f"{NO_COMPARISON} {comparison.pace_unavailable_reason}{so_far}")
    return lines


def pace_line(comparison: StanceComparison) -> str:
    left = 12 - (comparison.months_reported or 0)
    line = (
        f"First {comparison.months_reported} months: "
        f"{_change(comparison.reported_growth)} against the same months last year. "
        f"To meet the consensus, the remaining {left} months must show "
        f"{_change(comparison.needed_growth)} (analysts' range: "
        f"{comparison.needed_growth_low:+.1%} to "
        f"{comparison.needed_growth_high:+.1%}). "
        + (
            f"Growth so far is {_PACE_WORDS[comparison.pace]}."
            if comparison.pace
            else f"No verdict: {comparison.pace_unavailable_reason}"
        )
    )
    if comparison.gaap_eps_growth is not None:
        line += (
            " Reported (GAAP) EPS over the same months, one-off items included: "
            f"{_change(comparison.gaap_eps_growth)}."
        )
    return line


def guidance_line(comparison: StanceComparison) -> str | None:
    if comparison.guidance_vs_consensus is None:
        return None
    reading = {
        "above": "above consensus",
        "below": "below consensus",
        "in_line": "in line with consensus",
        None: "a minimum, so it does not show a result below consensus",
    }[comparison.guidance_reading]
    return (
        f"Company guidance is {comparison.guidance_vs_consensus:+.1%} against "
        f"the consensus average: {reading}."
    )


def _change(rate: float | None) -> str:
    return f"{rate or 0:+.1%} growth"


def comparison_percentages(comparison: StanceComparison) -> list[float]:
    rates = (
        comparison.reported_growth,
        comparison.needed_growth,
        comparison.needed_growth_low,
        comparison.needed_growth_high,
        comparison.guidance_vs_consensus,
        comparison.gaap_eps_growth,
    )
    return [rate * 100 for rate in rates if rate is not None]
