"""Code checks that turn T5 stance drafts into ``ExpectationStance`` items.

The model argues both sides, weighs them, and chooses the stance; code never picks
one. Code controls two things around that choice:

- validity: a stance becomes ``unclear`` when fewer analysts than the policy
  minimum cover the figure, when nothing on its side (a computed signal or a
  checked fact) cites a filing or company fact, when its reasoning fails the
  numeric check, or when the company's own guidance points the other way by more
  than the tolerance;
- confidence: the model's level is capped by how many computed signals agree
  (``signals.confidence_limit``). A thin case keeps its direction at low
  confidence, so the outcome eval can still grade it.

A one-off item is no argument about adjusted EPS, which leaves it out. A consensus
that may not yet reflect recent events adds a note, not a change.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.schemas.asset_thesis import (
    Confidence,
    ConsensusFigure,
    ConsensusFreshness,
    ConsensusSignal,
    ExpectationStance,
    InvalidationSignal,
    StanceCheck,
    StanceComparison,
    StancePoint,
    Text,
    ThesisClaim,
    WatchLocation,
)
from app.workflows.asset_thesis.claim_text import is_speculation
from app.workflows.asset_thesis.consensus.comparison import is_one_off
from app.workflows.asset_thesis.consensus.signals import (
    confidence_limit,
    lower_confidence,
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


class PointDraft(BaseModel):
    fact: ThesisClaim
    effect: Text
    weight: Literal["light", "heavy"]


class StanceDraft(BaseModel):
    """Both cases come before the stance, so the model weighs before it commits.

    There is no "unclear": a mixed picture is a stance with low confidence, which
    can be graded later. Only a failed check makes a stance unclear.
    """

    case_above: list[PointDraft] = Field(min_length=1, max_length=2)
    case_below: list[PointDraft] = Field(min_length=1, max_length=2)
    weighing: Text
    stance: Literal["above", "in_line", "below"]
    confidence: Confidence
    would_change_if: SignalDraft | None


@dataclass(frozen=True)
class StancePolicy:
    min_analysts: int
    guidance_tolerance: float

    def __post_init__(self) -> None:
        if self.min_analysts < 1 or not 0 <= self.guidance_tolerance < 0.5:
            raise ValueError("Stance policy values are out of range.")


_METRIC = {"revenue": "revenue", "eps": "EPS"}
_OWN_VIEW = re.compile(r"\bour view\b", re.IGNORECASE)
_WORDS = re.compile(r"[a-z]{3,}|\d+(?:\.\d+)?")
_FORMS = ("8-K", "10-Q", "10-K")  # A form name alone is not a signal.
_REMOVED = "The generated reasoning was removed by a code check."
_NOT_GIVEN = "No stance was given for this figure."


def finalize_stance(
    draft: StanceDraft | None,
    figure: ConsensusFigure,
    comparison: StanceComparison,
    signals: list[ConsensusSignal],
    freshness: ConsensusFreshness,
    *,
    policy: StancePolicy,
    sourced_ids: set[str],
    next_earnings: date | None,
    problem: Callable[[ThesisClaim], str | None],
) -> tuple[ExpectationStance, list[str]]:
    """``draft``: None when too few analysts cover the figure to ask the model.
    ``sourced_ids``: evidence IDs of filings and company facts."""
    notes: list[str] = []
    reasons: list[str] = []
    if figure.analysts < policy.min_analysts:
        reasons.append(
            f"only {figure.analysts} analysts cover it (minimum {policy.min_analysts})"
        )
    above: list[StancePoint] = []
    below: list[StancePoint] = []
    reasoning = ThesisClaim(text=_NOT_GIVEN, evidence_ids=[])
    if draft is not None:
        above = _points(draft.case_above, figure, signals, problem, notes)
        below = _points(draft.case_below, figure, signals, problem, notes)
        # The reasoning is an inference from all the evidence, so it inherits the
        # sources.
        reasoning = ThesisClaim(
            text=draft.weighing,
            evidence_ids=_unique(
                [
                    *_cited([*above, *below]),
                    *(e for signal in signals for e in signal.evidence_ids),
                ]
            ),
        )
        if issue := problem(reasoning):
            reasons.append(f"the reasoning {issue}")
            reasoning = ThesisClaim(text=_REMOVED, evidence_ids=[])
        side = {"above": above, "below": below}.get(draft.stance, [*above, *below])
        facts = [point for point in side if point.kind == "fact"]
        computed = any(signal.reading == draft.stance for signal in signals)
        if not computed and not set(_cited(facts)) & sourced_ids:
            reasons.append("no computed signal or sourced fact is on its side")
        if {comparison.guidance_reading, draft.stance} == {"above", "below"}:
            reasons.append(
                "the company's own guidance is "
                f"{comparison.guidance_vs_consensus or 0:+.1%} vs consensus, which "
                f"contradicts '{draft.stance}'"
            )
    stance = "unclear" if reasons or draft is None else draft.stance
    check_notes = list(reasons)
    confidence = None
    if stance != "unclear" and draft is not None:
        limit = confidence_limit(stance, signals)
        confidence = lower_confidence(draft.confidence, limit)
        if confidence != draft.confidence:
            check_notes.append(
                f"Confidence lowered from {draft.confidence} to {confidence}: the "
                "computed signals do not support more."
            )
    if freshness.label == "catching_up":
        check_notes.append(
            "The consensus may not yet reflect recent events: " + freshness.explanation
        )
    if reasons:
        notes.append(
            f"stance {figure.item}: {draft.stance if draft else 'no stance'} "
            "downgraded to unclear; " + "; ".join(reasons)
        )
    signal = draft.would_change_if if draft is not None else None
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
    return (
        ExpectationStance(
            item=figure.item,
            consensus=figure,
            stance=stance,
            confidence=confidence,
            signals=signals,
            case_above=above,
            case_below=below,
            reasoning=reasoning,
            comparison=comparison,
            would_change_if=signal.finalize(next_earnings) if signal else None,
            resolves_on=f"{_METRIC[metric]} in the FY{figure.fiscal_year} 10-K",
            check=StanceCheck(
                status="downgraded" if reasons else "kept", notes=check_notes
            ),
        ),
        notes,
    )


def _points(
    drafts: list[PointDraft],
    figure: ConsensusFigure,
    computed: list[ConsensusSignal],
    problem: Callable[[ThesisClaim], str | None],
    notes: list[str],
) -> list[StancePoint]:
    """The arguments that survive the checks on their fact and their effect."""
    points: list[StancePoint] = []
    for draft in drafts:
        fact = draft.fact
        issue = problem(fact) or problem(
            ThesisClaim(text=draft.effect, evidence_ids=[])
        )
        if issue is None and not fact.evidence_ids:
            issue = "cites no source"
        if issue is None and figure.eps_basis == "adjusted" and is_one_off(fact.text):
            issue = "is a one-off item, which adjusted EPS leaves out"
        if issue is None and _OWN_VIEW.search(fact.text):
            issue = "cites the thesis's own view as a fact"
        if issue is None and any(_repeats(fact.text, s.text) for s in computed):
            issue = "repeats a computed signal, which code already placed"
        if issue is not None:
            notes.append(f"stance {figure.item}: dropped a point; it {issue}")
            continue
        # Nobody can know the future, so "demand could slow" may be argued. It is
        # labelled for what it is, and it never weighs as much as something seen.
        guess = is_speculation(fact.text)
        points.append(
            StancePoint(
                claim=fact,
                kind="inference" if guess else "fact",
                effect=draft.effect,
                weight="light" if guess else draft.weight,
            )
        )
    return points


def _repeats(text: str, signal: str) -> bool:
    """At least three words in five, numbers included, come from the signal."""
    words = set(_WORDS.findall(text.casefold()))
    return len(words & set(_WORDS.findall(signal.casefold()))) >= 0.6 * len(words)


def _cited(points: list[StancePoint]) -> list[str]:
    return _unique(e for point in points for e in point.claim.evidence_ids)


def _unique(ids: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(ids))
