"""Code checks that turn T5 stance drafts into ``ExpectationStance`` items.

One stance per consensus figure. A stance other than ``unclear`` (``in_line``
included: agreeing with consensus is a claim too) is downgraded to ``unclear``
when:
- fewer analysts than the policy minimum cover the figure;
- it cites no filing excerpt or company fact;
- its reasoning fails the numeric check;
- the company's own guidance points the other way by more than the tolerance.
A consensus that may not yet reflect recent events adds a note, not a change.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.schemas.asset_thesis import (
    ConsensusFigure,
    ConsensusFreshness,
    ExpectationStance,
    GuidanceItem,
    InvalidationSignal,
    StanceCheck,
    StanceItemId,
    Text,
    ThesisClaim,
    WatchLocation,
)


class SignalDraft(BaseModel):
    signal: Text
    direction_if_seen: Literal["above", "below"] | None
    form: Literal["8-K", "10-Q", "10-K"]
    item: Text | None = Field(description="8-K item number, e.g. 2.02; else null.")

    def finalize(self, next_earnings: date | None) -> InvalidationSignal:
        # Item numbers exist only for 8-Ks; a "10-Q item 2.02" is a model slip.
        item = (self.item or "").strip() or None if self.form == "8-K" else None
        expected = next_earnings if item == "2.02" else None
        return InvalidationSignal(
            signal=self.signal,
            direction_if_seen=self.direction_if_seen,
            where=WatchLocation(form=self.form, item=item, expected_by=expected),
        )


class StanceDraft(BaseModel):
    item: StanceItemId
    stance: Literal["above", "in_line", "below", "unclear"]
    reasoning: ThesisClaim
    would_change_if: SignalDraft | None


@dataclass(frozen=True)
class StancePolicy:
    min_analysts: int
    guidance_tolerance: float

    def __post_init__(self) -> None:
        if self.min_analysts < 1 or not 0 <= self.guidance_tolerance < 0.5:
            raise ValueError("Stance policy values are out of range.")


_METRIC = {"revenue": "revenue", "eps": "EPS"}


def finalize_stances(
    drafts: list[StanceDraft],
    figures: list[ConsensusFigure],
    guidance: list[GuidanceItem],
    freshness: ConsensusFreshness,
    *,
    policy: StancePolicy,
    sourced_ids: set[str],
    next_earnings: date | None,
    problem: Callable[[ThesisClaim], str | None],
) -> tuple[list[ExpectationStance], list[str]]:
    """``sourced_ids``: evidence IDs of filings and company facts."""
    by_item: dict[str, StanceDraft] = {}
    for draft in drafts:
        by_item.setdefault(draft.item, draft)
    stances: list[ExpectationStance] = []
    notes: list[str] = []
    for figure in figures:
        draft = by_item.get(figure.item)
        metric = figure.item.split("_")[0]
        if draft is None:
            draft = StanceDraft(
                item=figure.item,
                stance="unclear",
                reasoning=ThesisClaim(
                    text="No stance was given for this figure.", evidence_ids=[]
                ),
                would_change_if=None,
            )
        reasons: list[str] = []
        reasoning = draft.reasoning
        issue = problem(reasoning)
        if issue:
            reasons.append(f"the reasoning {issue}")
            reasoning = ThesisClaim(
                text="The generated reasoning was removed by a code check.",
                evidence_ids=[],
            )
        if draft.stance != "unclear":
            if figure.analysts < policy.min_analysts:
                reasons.append(
                    f"only {figure.analysts} analysts cover it (minimum "
                    f"{policy.min_analysts})"
                )
            if not set(reasoning.evidence_ids) & sourced_ids:
                reasons.append("it cites no filing or company fact")
            conflict = _guidance_conflict(draft.stance, figure, guidance, policy)
            if conflict:
                reasons.append(conflict)
        stance = "unclear" if reasons else draft.stance
        check_notes = list(reasons)
        if freshness.label == "catching_up":
            check_notes.append(
                "The consensus may not yet reflect recent events: "
                + freshness.explanation
            )
        if reasons:
            notes.append(
                f"stance {figure.item}: {draft.stance} downgraded to unclear; "
                + "; ".join(reasons)
            )
        stances.append(
            ExpectationStance(
                item=figure.item,
                consensus=figure,
                stance=stance,
                reasoning=reasoning,
                would_change_if=(
                    draft.would_change_if.finalize(next_earnings)
                    if draft.would_change_if
                    else None
                ),
                resolves_on=f"{_METRIC[metric]} in the FY{figure.fiscal_year} 10-K",
                check=StanceCheck(
                    status="downgraded" if reasons else "kept", notes=check_notes
                ),
            )
        )
    return stances, notes


def _guidance_conflict(
    stance: str,
    figure: ConsensusFigure,
    guidance: list[GuidanceItem],
    policy: StancePolicy,
) -> str | None:
    metric = figure.item.split("_")[0]
    for item in guidance:
        if (
            item.metric != metric
            or item.fiscal_year != figure.fiscal_year
            or item.vs_consensus is None
        ):
            continue
        if stance == "above" and item.vs_consensus < -policy.guidance_tolerance:
            return (
                f"the company's own guidance is {item.vs_consensus:+.1%} vs "
                "consensus, which contradicts 'above'"
            )
        if stance == "below" and item.vs_consensus > policy.guidance_tolerance:
            return (
                f"the company's own guidance is {item.vs_consensus:+.1%} vs "
                "consensus, which contradicts 'below'"
            )
    return None
