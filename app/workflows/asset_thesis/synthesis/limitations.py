"""What this thesis could not establish, written by code from what it knows.

The model used to write these, and a claim that something is missing cannot be
checked against a source. Code knows exactly which input was unavailable.
"""

import re

from app.domain.schemas.asset_thesis import (
    StanceComparison,
    StanceItemId,
    ThesisCatalyst,
    ThesisClaim,
    ThesisMarketExpectations,
    ThesisRisksAndInvalidation,
)
from app.workflows.asset_thesis.state import PreparedThesisData

_MAX_LIMITATIONS = 6
_FACT_GAP = re.compile(r"^([a-z_]+) for period ending \d{4}-\d{2}-\d{2}:")


def build_limitations(
    prepared: PreparedThesisData,
    market: ThesisMarketExpectations,
    comparisons: dict[StanceItemId, StanceComparison],
    catalysts: list[ThesisCatalyst],
    risks: ThesisRisksAndInvalidation,
    *,
    min_analysts: int,
) -> list[ThesisClaim]:
    lines: list[str] = []
    thin = [f for f in market.consensus if f.analysts < min_analysts]
    if thin:
        lines.append(
            f"Fewer than {min_analysts} analysts cover {_figures(thin)}, so the "
            "thesis takes no stance there."
        )
    uncompared = [
        figure
        for figure in market.consensus
        if figure.item.endswith("current_year")
        and (c := comparisons.get(figure.item)) is not None
        and c.pace is None
    ]
    for figure in uncompared:
        reason = comparisons[figure.item].pace_unavailable_reason
        lines.append(
            f"Results so far could not be compared with {_figures([figure])}. {reason}"
        )
    unsized = sum(
        item.exposure.materiality == "undetermined"
        for item in [*catalysts, *risks.risks]
    )
    total = len(catalysts) + len(risks.risks)
    if unsized:
        lines.append(
            f"The sources used do not establish the size of {unsized} of the {total} "
            "catalysts and risks."
        )
    gaps = list(
        dict.fromkeys(
            gap.removeprefix("Expectations: ")
            for gap in [
                *prepared.coverage.limitations,
                *prepared.data_gaps,
                *market.limitations,
            ]
        )
    )
    missing_facts = dict.fromkeys(
        match[1].replace("_", " ") for gap in gaps if (match := _FACT_GAP.match(gap))
    )
    if missing_facts:
        lines.append(
            "SEC structured data has no matching figure, for at least one period, "
            f"for: {', '.join(missing_facts)}."
        )
    lines += [gap for gap in gaps if not _FACT_GAP.match(gap)]
    return [ThesisClaim(text=t, evidence_ids=[]) for t in lines[:_MAX_LIMITATIONS]]


def _figures(figures) -> str:
    names = {"revenue": "revenue", "eps": "EPS"}
    return "the consensus for " + " and ".join(
        f"FY{f.fiscal_year} {names[f.item.split('_')[0]]}" for f in figures
    )
