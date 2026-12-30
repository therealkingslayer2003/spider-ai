"""Deterministic check after the catalyst and risk branches; makes no LLM calls."""

import logging
from dataclasses import dataclass
from datetime import datetime

from app.domain.schemas.asset_thesis import (
    MarketCalendarEvidence,
    MarketExpectationsEvidence,
    MarketPriceEvidence,
    ThesisCatalyst,
    ThesisEvidence,
    ThesisRisksAndInvalidation,
    referenced_evidence_ids,
)
from app.workflows.asset_thesis.data_preparation.freshness import EASTERN

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ConsistencyResult:
    catalysts: list[ThesisCatalyst]
    risks: ThesisRisksAndInvalidation
    dropped_claims: list[str]


def check_consistency(
    catalysts: list[ThesisCatalyst],
    risks: ThesisRisksAndInvalidation,
    evidence: list[ThesisEvidence],
    as_of: datetime,
) -> ConsistencyResult:
    """Drop claims with invalid citations and merge duplicates within each section.

    A catalyst and a risk citing the same event both stay: they answer different
    questions (what could move a consensus figure vs what would invalidate the
    thesis).
    Catalysts merge only when the title also matches: distinct events often cite
    the same filing excerpts, and losing an event is worse than keeping a
    near-duplicate.
    """
    checker = _CitationChecker(evidence, as_of)
    kept_catalysts: dict[tuple, ThesisCatalyst] = {}
    for catalyst in catalysts:
        if not checker.accepts(catalyst, f"catalyst '{catalyst.title}'"):
            continue
        key = (
            _normalized(catalyst.title),
            catalyst.disclosed_on,
            frozenset(catalyst.evidence_ids),
        )
        existing = kept_catalysts.get(key)
        if existing is None:
            kept_catalysts[key] = catalyst
            continue
        merged_links = list(
            dict.fromkeys(existing.linked_items + catalyst.linked_items)
        )
        kept_catalysts[key] = existing.model_copy(update={"linked_items": merged_links})
        checker.dropped.append(
            f"catalyst '{catalyst.title}': duplicate of '{existing.title}'"
        )

    kept_risks = {}
    for risk in risks.risks:
        if not checker.accepts(risk, f"risk '{risk.observable_risk}'"):
            continue
        key = (_normalized(risk.observable_risk), frozenset(risk.evidence_ids))
        if key in kept_risks:
            checker.dropped.append(f"risk '{risk.observable_risk}': duplicate")
            continue
        kept_risks[key] = risk

    thesis_gaps = [
        claim
        for claim in risks.thesis_gaps
        if checker.accepts(claim, f"thesis gap '{claim.text}'")
    ]
    return ConsistencyResult(
        catalysts=list(kept_catalysts.values()),
        risks=ThesisRisksAndInvalidation(
            risks=list(kept_risks.values()), thesis_gaps=thesis_gaps
        ),
        dropped_claims=checker.dropped,
    )


class _CitationChecker:
    def __init__(self, evidence: list[ThesisEvidence], as_of: datetime) -> None:
        self._known = {source.evidence_id for source in evidence}
        self._after_cutoff = {
            source.evidence_id for source in evidence if _published_after(source, as_of)
        }
        self.dropped: list[str] = []

    def accepts(self, claim: object, label: str) -> bool:
        cited = referenced_evidence_ids(claim)
        unknown = sorted(cited - self._known)
        if unknown:
            # Typically a model-invented ID: the claim is unsupported.
            logger.warning(
                "thesis.consistency.dropped %s unknown_ids=%s", label, unknown
            )
            self.dropped.append(f"{label}: unknown evidence IDs {', '.join(unknown)}")
            return False
        late = sorted(cited & self._after_cutoff)
        if late:
            # Only eligible evidence is supplied, so this indicates a pipeline bug.
            logger.error(
                "thesis.consistency.dropped %s post_cutoff_ids=%s", label, late
            )
            self.dropped.append(
                f"{label}: evidence published after as_of {', '.join(late)}"
            )
            return False
        return True


def _normalized(text: str) -> str:
    return " ".join(text.casefold().split())


def _published_after(source: ThesisEvidence, as_of: datetime) -> bool:
    if isinstance(source, MarketPriceEvidence):
        return source.price_as_of > as_of
    if isinstance(source, MarketCalendarEvidence | MarketExpectationsEvidence):
        # Calendars and expectations have no history: a same-ET-day observation
        # is the as_of view.
        return (
            source.observed_at.astimezone(EASTERN).date()
            > as_of.astimezone(EASTERN).date()
        )
    return source.filed_on > as_of.date()
