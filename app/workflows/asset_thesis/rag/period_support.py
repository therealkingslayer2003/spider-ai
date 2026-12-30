"""Conservative fiscal-period provenance for direct monetary answers."""

import re

from app.domain.schemas.asset_thesis import ThesisClaim
from app.filings.schemas import FilingPackedContext
from app.workflows.asset_thesis.rag.schemas import FilingResearchAnswer

_FISCAL_QUARTER = re.compile(
    r"\b(?:Q([1-4])\s*FY(20\d{2})|FY(20\d{2})\s*Q([1-4]))\b", re.I
)
_TABLE_DATE = re.compile(
    r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* "
    r"\d{1,2},\s*(?:19|20)\d{2}\b",
    re.I,
)
_MONETARY_AMOUNT = re.compile(
    r"\$\s*\d|\b\d[\d,]*(?:\.\d+)?\s+(?:million|billion)\b", re.I
)
_QUARTER_NAMES = ("first", "second", "third", "fourth")


def _dates(text: str) -> set[str]:
    return {" ".join(value.casefold().split()) for value in _TABLE_DATE.findall(text)}


def ground_fiscal_answer(
    answer: FilingResearchAnswer, context: FilingPackedContext
) -> FilingResearchAnswer:
    """Add an explicit same-document period citation or abstain from a direct amount."""
    match = _FISCAL_QUARTER.search(context.request.question)
    if (
        match is None
        or answer.status != "answered"
        or answer.answer is None
        or answer.supported_claims
        or not _MONETARY_AMOUNT.search(answer.answer.text)
    ):
        return answer

    quarter = int(match.group(1) or match.group(4))
    year = match.group(2) or match.group(3)
    assert year is not None
    label = re.compile(
        rf"\b(?:Q{quarter}\s*FY\s*{year}|"
        rf"{_QUARTER_NAMES[quarter - 1]}\s+quarter\s+of\s+fiscal\s+year\s+{year})\b",
        re.I,
    )
    cited = [
        context.citations[evidence_id]
        for evidence_id in answer.answer.evidence_ids
        if evidence_id in context.citations
    ]
    if any(
        label.search(item.text + " " + " ".join(item.source.section_path))
        for item in cited
    ):
        return answer

    for cited_item in cited:
        cited_dates = _dates(cited_item.text)
        if not cited_dates:
            continue
        for evidence_id, bridge in context.citations.items():
            if (
                bridge.source.document == cited_item.source.document
                and label.search(
                    bridge.text + " " + " ".join(bridge.source.section_path)
                )
                and cited_dates.intersection(_dates(bridge.text))
            ):
                grounded = answer.model_copy(deep=True)
                assert grounded.answer is not None
                if evidence_id not in grounded.answer.evidence_ids:
                    grounded.answer.evidence_ids.append(evidence_id)
                return grounded

    requested_period = f"Q{quarter} FY{year}"
    return FilingResearchAnswer(
        status="insufficient_evidence",
        missing_data=[
            ThesisClaim(
                text=(
                    f"Actual {requested_period} result is not established by the "
                    "selected SEC filing excerpts."
                ),
                evidence_ids=[],
            )
        ],
    )
