"""The T1/T2 baseline rendered for the T3 and T4 prompts.

Catalysts and risks are judged against the baseline: the exposure map gives the
denominator for materiality, and the analyst consensus is what an event could
push above or below. The block is background, not evidence: it carries no
labels, and its figures are code-computed, so the numeric guard allows them.
"""

from dataclasses import dataclass, field

from app.domain.schemas.asset_thesis import (
    ConsensusFigure,
    GuidanceItem,
    ThesisAssetOverview,
)
from app.domain.schemas.market_expectations import TargetSummary
from app.workflows.asset_thesis.consensus.comparison import ADJUSTED_EPS


@dataclass(frozen=True)
class BaselineBlock:
    text: str
    computed_percentages: set[float] = field(default_factory=set)


def build_baseline_block(
    overview: ThesisAssetOverview,
    figures: list[ConsensusFigure],
    guidance: list[GuidanceItem],
    targets: TargetSummary | None = None,
    price: float | None = None,
) -> BaselineBlock:
    percents: set[float] = set()

    def pct(rate: float) -> str:
        value = round(rate * 100, 1)
        percents.add(value)
        return f"{value:+g}%"

    lines = ["Revenue breakdown (business lines; share of total revenue):"]
    for line in overview.exposure_map:
        if line.revenue_share is not None:
            value = round(line.revenue_share * 100, 1)
            percents.add(value)
            lines.append(
                f"- {line.business_line}: {value:g}% of revenue "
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
        f"Main idea to test ({hypothesis.status}): {hypothesis.statement.text}",
        f"Consensus items it affects: {', '.join(hypothesis.affected_items)}",
        "Strongest alternative explanation: "
        f"{hypothesis.strongest_alternative_explanation.text}",
        "",
        "What the price reflects (analyst consensus, by item ID):",
    ]
    for figure in figures:
        growth = (
            f", {pct(figure.growth)} vs FY{figure.fiscal_year - 1}"
            if figure.growth is not None
            else ""
        )
        lines.append(
            f"- {figure.item} (FY{figure.fiscal_year}): "
            f"{money(figure.average, figure.unit)}{growth}; {figure.analysts} "
            f"analysts, range {money(figure.low, figure.unit)} to "
            f"{money(figure.high, figure.unit)}"
            + (f". {ADJUSTED_EPS}" if figure.eps_basis == "adjusted" else "")
        )
    if not figures:
        lines.append("- (no consensus available; link no item to consensus)")
    if guidance:
        lines += ["", "Management guidance (from the latest filings):"]
        for item in guidance:
            versus = (
                f" (midpoint {pct(item.vs_consensus)} vs consensus)"
                if item.vs_consensus is not None
                else ""
            )
            lines.append(f"- {item.period}, {item.metric}: {item.statement}{versus}")
    if targets is not None:
        lines += [
            "",
            f"Analyst price targets ({targets.firms} firms): median "
            f"${targets.median:,.2f}"
            + (
                f", bear ${targets.bear:,.2f}, bull ${targets.bull:,.2f}"
                if targets.bear is not None and targets.bull is not None
                else ""
            )
            + (f"; reference price ${price:,.2f}" if price is not None else ""),
        ]
    return BaselineBlock(text="\n".join(lines), computed_percentages=percents)


def money(value: float, unit: str) -> str:
    sign = "-" if value < 0 else ""
    if unit == "USD_per_share":
        return f"{sign}${abs(value):,.2f} per share"
    for size, word in ((1e9, "billion"), (1e6, "million")):
        if abs(value) >= size:
            return f"{sign}${abs(value) / size:,.2f} {word}"
    return f"{sign}${abs(value):,.0f}"
