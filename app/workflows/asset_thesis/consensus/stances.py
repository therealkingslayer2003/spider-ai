"""Code checks that turn T5 stance drafts into ``ExpectationStance`` items.

The model chooses the stance and argues for it; code never picks one. Code only
checks that the argument stands on valid facts. One stance per consensus figure;
any stance other than ``unclear`` (``in_line`` included: agreeing with consensus
is a claim too) is downgraded to ``unclear`` when:
- fewer analysts than the policy minimum cover the figure;
- no stated fact survives the checks and cites a filing or company fact (a
  one-off item is no fact about adjusted EPS, which leaves it out);
- its reasoning fails the numeric check;
- its stated basis cannot carry it: guidance or reported results that were never
  compared like for like with this figure, or that code reads differently;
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
    InvalidationSignal,
    StanceCheck,
    StanceComparison,
    StanceItemId,
    Text,
    ThesisClaim,
    WatchLocation,
)
from app.workflows.asset_thesis.claim_text import is_speculation
from app.workflows.asset_thesis.consensus.comparison import is_one_off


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
    """Facts come before the stance, so the model gathers evidence first."""

    facts: list[ThesisClaim] = Field(max_length=3)
    reasoning: Text
    basis: Literal["guidance", "reported_results", "development", "none"]
    stance: Literal["above", "in_line", "below", "unclear"]
    strength: Literal["weak", "moderate", "strong"]
    would_change_if: SignalDraft | None


@dataclass(frozen=True)
class StancePolicy:
    min_analysts: int
    guidance_tolerance: float

    def __post_init__(self) -> None:
        if self.min_analysts < 1 or not 0 <= self.guidance_tolerance < 0.5:
            raise ValueError("Stance policy values are out of range.")


_METRIC = {"revenue": "revenue", "eps": "EPS"}
_FORMS = ("8-K", "10-Q", "10-K")  # A form name alone is not a signal.
_REMOVED = "The generated reasoning was removed by a code check."
_NOT_GIVEN = "No stance was given for this figure."


def finalize_stances(
    drafts: dict[StanceItemId, StanceDraft],
    figures: list[ConsensusFigure],
    comparisons: dict[StanceItemId, StanceComparison],
    freshness: ConsensusFreshness,
    *,
    policy: StancePolicy,
    sourced_ids: set[str],
    next_earnings: date | None,
    problem: Callable[[ThesisClaim], str | None],
) -> tuple[list[ExpectationStance], list[str]]:
    """``sourced_ids``: evidence IDs of filings and company facts."""
    stances: list[ExpectationStance] = []
    notes: list[str] = []
    for figure in figures:
        draft = drafts.get(figure.item) or StanceDraft(
            facts=[],
            reasoning=_NOT_GIVEN,
            basis="none",
            stance="unclear",
            strength="weak",
            would_change_if=None,
        )
        comparison = comparisons.get(figure.item, StanceComparison())
        facts: list[ThesisClaim] = []
        for fact in draft.facts:
            issue = problem(fact)
            if issue is None and not fact.evidence_ids:
                issue = "cites no source"
            if issue is None and is_speculation(fact.text):
                issue = "is speculation, not a fact"
            if issue is None and figure.eps_basis == "adjusted":
                if is_one_off(fact.text):
                    issue = "is a one-off item, which adjusted EPS leaves out"
            if issue is None:
                facts.append(fact)
            else:
                notes.append(f"stance {figure.item}: dropped a fact; it {issue}")
        reasons: list[str] = []
        cited = list(dict.fromkeys(e for fact in facts for e in fact.evidence_ids))
        # The reasoning is an inference from the facts, so it inherits their sources.
        reasoning = ThesisClaim(text=draft.reasoning, evidence_ids=cited)
        issue = problem(reasoning)
        if issue:
            reasons.append(f"the reasoning {issue}")
            reasoning = ThesisClaim(text=_REMOVED, evidence_ids=[])
        if draft.stance != "unclear":
            if figure.analysts < policy.min_analysts:
                reasons.append(
                    f"only {figure.analysts} analysts cover it (minimum "
                    f"{policy.min_analysts})"
                )
            if not set(cited) & sourced_ids:
                reasons.append("no stated fact cites a filing or company fact")
            reasons += _invalid_basis(draft, comparison)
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
        signal = draft.would_change_if
        if signal is not None:
            issue = None
            if signal.signal in _FORMS:
                issue = "names only a form"
            elif stance != "unclear" and signal.direction_if_seen == stance:
                issue = f"points the same way as the stance ('{stance}')"
            elif figure.eps_basis == "adjusted" and is_one_off(signal.signal):
                issue = "is a one-off item, which adjusted EPS leaves out"
            if issue:
                notes.append(f"stance {figure.item}: dropped its signal; it {issue}")
                signal = None
        metric = figure.item.split("_")[0]
        stances.append(
            ExpectationStance(
                item=figure.item,
                consensus=figure,
                stance=stance,
                basis=draft.basis,
                strength=None if stance == "unclear" else draft.strength,
                facts=facts,
                reasoning=reasoning,
                comparison=comparison,
                would_change_if=signal.finalize(next_earnings) if signal else None,
                resolves_on=f"{_METRIC[metric]} in the FY{figure.fiscal_year} 10-K",
                check=StanceCheck(
                    status="downgraded" if reasons else "kept", notes=check_notes
                ),
            )
        )
    return stances, notes


def _invalid_basis(draft: StanceDraft, comparison: StanceComparison) -> list[str]:
    """Why the comparison the stance rests on does not support it, if it doesn't."""
    stance = draft.stance
    guidance = comparison.guidance_reading
    if stance in ("above", "below") and guidance in ("above", "below"):
        if guidance != stance:
            return [
                "the company's own guidance is "
                f"{comparison.guidance_vs_consensus:+.1%} vs consensus, which "
                f"contradicts '{stance}'"
            ]
    if draft.basis == "none":
        return ["it names no basis for the stance"]
    if draft.basis == "guidance":
        if guidance is None:
            return ["no company guidance could be compared with this figure"]
        if guidance != stance:
            return [f"guidance reads {guidance.replace('_', ' ')}, not '{stance}'"]
    if draft.basis == "development" and stance == "in_line":
        # A development is what analysts may have missed, so it moves a figure away
        # from the consensus. Offsetting developments do not show a match with it.
        if comparison.pace != "on_pace" and guidance != "in_line":
            return ["a development alone does not show a result in line"]
    if draft.basis == "reported_results":
        if comparison.pace is None:
            return [
                "reported results cannot be compared like for like with this figure"
            ]
        # in_line stays open: the model may argue that a fast start will slow.
        shows = {"ahead": "above", "behind": "below", "on_pace": "in_line"}
        if stance != "in_line" and shows[comparison.pace] != stance:
            return [
                f"reported growth so far is {comparison.pace.replace('_', ' ')}, "
                f"which does not show '{stance}'"
            ]
    return []
