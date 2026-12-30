"""Exposure map in code: revenue shares from cited amounts and total revenue."""

from datetime import timedelta

from app.domain.schemas.asset_thesis import BusinessLineExposure, ThesisFinancialInput
from app.domain.schemas.thesis_data import PreparedFinancials
from app.workflows.asset_thesis.overview.draft import BusinessLineDraft

_SCALE = {"units": 1, "thousands": 1e3, "millions": 1e6, "billions": 1e9}
_PERIOD_TOLERANCE = timedelta(days=7)
# Lines of one breakdown and period cannot exceed total revenue (rounding aside).
_MAX_BREAKDOWN_SUM = 1.02


def build_exposure_map(
    lines: list[BusinessLineDraft], financials: PreparedFinancials | None
) -> tuple[list[BusinessLineExposure], set[str]]:
    """Return the exposure map and the Company Facts IDs it cites as totals."""
    computed = [_share(line, financials) for line in lines]
    groups: dict[tuple, float] = {}
    for line, (share, _, _) in zip(lines, computed, strict=True):
        if share is not None:
            key = _group(line)
            groups[key] = groups.get(key, 0.0) + share
    inconsistent = {key for key, total in groups.items() if total > _MAX_BREAKDOWN_SUM}

    exposures: list[BusinessLineExposure] = []
    used_totals: set[str] = set()
    for line, (share, reason, total) in zip(lines, computed, strict=True):
        if share is not None and _group(line) in inconsistent:
            share, total = None, None
            reason = (
                "Shares for this breakdown and period sum to more than total "
                "revenue; the copied amounts or periods are inconsistent."
            )
        evidence = list(line.evidence_ids)
        if total is not None:
            evidence.extend(e for e in total.evidence_ids if e not in evidence)
            used_totals.update(total.evidence_ids)
        exposures.append(
            BusinessLineExposure(
                business_line=line.business_line,
                revenue_share=share,
                share_unavailable_reason=reason,
                period_end=line.period_end,
                evidence_ids=evidence,
            )
        )
    return exposures, used_totals


def _group(line: BusinessLineDraft) -> tuple:
    return (line.breakdown.casefold(), line.period_end, line.period_months)


def _share(
    line: BusinessLineDraft, financials: PreparedFinancials | None
) -> tuple[float | None, str | None, ThesisFinancialInput | None]:
    if line.reported_amount is None or line.scale is None:
        return None, line.note or "The filing excerpt gives no amount.", None
    if line.period_end is None or line.period_months is None:
        return None, "The reporting period of the amount is unclear.", None
    if not line.evidence_ids:
        return None, "The amount has no cited filing excerpt.", None
    total = _total_revenue(financials, line.period_end, line.period_months)
    if total is None or not total.value:
        return (
            None,
            f"No comparable {line.period_months}-month total revenue fact for "
            f"{line.period_end}.",
            None,
        )
    share = line.reported_amount * _SCALE[line.scale] / total.value
    if not 0 <= share <= 1:
        return None, "The amount does not fit total revenue; mapping unresolved.", None
    return share, None, total


def _total_revenue(
    financials: PreparedFinancials | None, end, months: int
) -> ThesisFinancialInput | None:
    if financials is None:
        return None
    pool = {12: financials.annual, 3: financials.quarterly}.get(months, [])
    for item in pool:
        if item.metric == "revenue" and abs(item.period_end - end) <= _PERIOD_TOLERANCE:
            return item
    return None
