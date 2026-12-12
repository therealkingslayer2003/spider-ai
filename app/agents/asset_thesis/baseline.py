"""The T1/T2 baseline rendered for the T3 and T4 prompts.

Catalysts and risks are judged against the baseline: the exposure map gives the
denominator for materiality, and the valuation assumptions are what an event
can change or reveal. The block is background, not evidence: it carries no
labels, and its figures are code-computed, so the numeric guard allows them.
"""

from dataclasses import dataclass, field

from app.agents.asset_thesis.valuation.label import model_range
from app.domain.schemas.asset_thesis import ThesisAssetOverview, ThesisValuation


@dataclass(frozen=True)
class BaselineBlock:
    text: str
    computed_percentages: set[float] = field(default_factory=set)


def build_baseline_block(
    overview: ThesisAssetOverview, valuation: ThesisValuation
) -> BaselineBlock:
    percents: set[float] = set()

    def pct(rate: float) -> str:
        value = round(rate * 100, 1)
        percents.add(value)
        return f"{value:g}%"

    lines = ["Exposure map (business lines; share of total revenue):"]
    for line in overview.exposure_map:
        if line.revenue_share is not None:
            lines.append(
                f"- {line.business_line}: {pct(line.revenue_share)} of revenue "
                f"(period ending {line.period_end})"
            )
        else:
            lines.append(
                f"- {line.business_line}: share unavailable "
                f"({line.share_unavailable_reason})"
            )
    if not overview.exposure_map:
        lines.append("- (no disclosed business lines)")

    hypothesis = overview.working_hypothesis
    lines += [
        "",
        f"Working hypothesis ({hypothesis.status}): {hypothesis.statement.text}",
        f"Assumptions it affects: {', '.join(hypothesis.affected_assumptions)}",
        "Strongest alternative explanation: "
        f"{hypothesis.strongest_alternative_explanation.text}",
        "",
        *_valuation_lines(valuation, pct),
    ]
    return BaselineBlock(text="\n".join(lines), computed_percentages=percents)


def _valuation_lines(valuation: ThesisValuation, pct) -> list[str]:
    if valuation.applicability == "not_applicable":
        return [f"Valuation model not applicable: {valuation.not_applicable_reason}"]
    lines = ["Valuation baseline (two-stage DCF, five forecast years):"]
    if valuation.assumptions is None:
        lines.append(
            f"- Assumptions unavailable: {valuation.assumptions_unavailable_reason}"
        )
    else:
        values = valuation.assumptions.values
        years = values.forecast_years
        lines += [
            "- revenue_growth by year: "
            + ", ".join(pct(year.revenue_growth) for year in years),
            "- operating_margin by year: "
            + ", ".join(pct(year.operating_margin) for year in years),
            f"- tax_rate: {pct(years[0].tax_rate)}; "
            "capital_expenditures_to_revenue: "
            f"{pct(years[0].capital_expenditures_to_revenue)}",
            f"- discount_rate: {pct(values.discount_rate)}; terminal_growth_rate: "
            f"{pct(values.terminal_growth_rate)}",
        ]
    for choice in valuation.scenario_choices:
        lines.append(f"- Scenario for {choice.assumption}: {choice.scenario}")
    value_range = model_range(
        [point.intrinsic_value_per_share.value for point in valuation.sensitivity]
    )
    price = valuation.reference_price.value
    for case in valuation.operating_cases:
        source = {
            "company_history": "weakest/strongest reported year",
            "policy_delta": "base -/+ policy step",
            "selected_assumptions": "the assumptions above",
        }[case.basis]
        lines.append(
            f"- {case.case.capitalize()} operating case ({source}): year-1 revenue "
            f"growth {pct(case.first_year_revenue_growth)}, operating margin "
            f"{pct(case.operating_margin)}"
        )
    if value_range is not None:
        lines.append(
            f"- Model range: ${value_range[0]:,.2f} to ${value_range[1]:,.2f} per "
            "share across the operating cases, discount rates, and terminal growth "
            "rates, under the stated assumptions"
        )
    if price is not None:
        lines.append(f"- Reference price: ${price:,.2f}")
    implied = valuation.price_implied_view
    if implied is not None:
        history = implied.historical_revenue_growth.value
        lines.append(
            "- The price implies "
            f"{pct(implied.implied_annual_revenue_growth)} annual revenue growth "
            f"over {implied.forecast_years} years"
            + (f" vs {pct(history)} historical" if history is not None else "")
        )
    return lines
