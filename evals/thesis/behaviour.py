"""E1 behaviour: does every run follow the rules? Code checks only, no model.

Two kinds of result per run:
- invariants, which must hold in every completed run (a failure is a bug):
  the contract validates, inputs match the frozen fingerprint, one stance per
  consensus figure, sourced non-unclear stances, no valuation words, no claims
  about analysts' reasons;
- rates, which describe behaviour the evals track over time: what the guards
  dropped and why, stance outcomes, lazy item linking, valid signal locations.
"""

import re
from collections import Counter
from statistics import mean

from pydantic import BaseModel, Field

from app.domain.schemas.asset_thesis import StockAssetThesis
from app.workflows.asset_thesis.consensus.freshness import SCHEDULED_EARNINGS_TITLE
from evals.thesis.claims import extract_claims
from evals.thesis.models import RunArtifact

# Form 8-K items (SEC General Instructions B).
EIGHT_K_ITEMS = frozenset(
    "1.01 1.02 1.03 1.04 1.05 2.01 2.02 2.03 2.04 2.05 2.06 3.01 3.02 3.03 "
    "4.01 4.02 5.01 5.02 5.03 5.04 5.05 5.06 5.07 5.08 6.01 6.02 6.03 6.04 "
    "6.05 7.01 8.01 9.01".split()
)
_VALUATION_WORDS = re.compile(
    r"\b(undervalued|overvalued|fairly[ -_]valued|cheap|expensive|price target of)\b",
    re.IGNORECASE,
)
# We only have analysts' numbers; their reasoning is paywalled. "analysts"
# must be the subject: "compared to analyst consensus due to X" is the model's
# own reasoning, not a claim about why analysts think something.
_ANALYST_REASONS = re.compile(
    r"\banalysts?\b"
    r"(?!['’]?s? (consensus|estimates?|expectations?|forecasts?|numbers?|figures?)\b)"
    r"[^.]{0,40}\b(believe|think|argue|worr(y|ied|ies)|are concerned|"
    r"because|due to|expect[s]? .{0,20} because)\b",
    re.IGNORECASE,
)
# Dropped-claim notes by the guard that produced them.
NOTE_CATEGORIES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("stance_downgraded", re.compile(r"downgraded to unclear")),
    ("unsupported_percentage", re.compile(r"unsupported (percentage|\d)")),
    ("valuation_word", re.compile(r"valuation word")),
    (
        "no_evidence",
        re.compile(
            r"no supplied evidence|: no (affected|invalidation|supplied)|no excerpt"
        ),
    ),
    ("guidance_numbers_cleared", re.compile(r"cleared numbers")),
    ("unsupplied_label", re.compile(r"unsupplied (evidence )?label")),
    ("schema_retry", re.compile(r"schema failure|failed validation")),
    ("evidence_request", re.compile(r"evidence request")),
    ("missing_input", re.compile(r"no filing corpus|no consensus")),
    (
        "exposure_unresolved",
        re.compile(r"not in the exposure map|judgment had no cited"),
    ),
    ("citation_invalid", re.compile(r"unknown evidence IDs|published after as_of")),
    ("duplicate_merged", re.compile(r"duplicate")),
)


class RunBehaviour(BaseModel):
    ticker: str
    expect: str
    status: str
    error: str | None = None
    seconds: float
    invariants: dict[str, bool] = Field(default_factory=dict)
    counts: dict[str, int] = Field(default_factory=dict)
    stances: dict[str, str] = Field(default_factory=dict)
    downgrade_reasons: list[str] = Field(default_factory=list)
    notes_by_category: dict[str, int] = Field(default_factory=dict)
    freshness: str | None = None
    path_ok: bool = Field(
        default=False, description="The run took the path its case expects."
    )
    violations: list[str] = Field(default_factory=list)


def categorize(note: str) -> str:
    for name, pattern in NOTE_CATEGORIES:
        if pattern.search(note):
            return name
    return "other"


def expected_path(run: RunArtifact) -> bool:
    """Did the case behave as the dataset says it should?

    A foreign filer may fail or degrade, but a degraded thesis must say that
    no 10-K is available rather than pretend to full coverage.
    """
    thesis = run.thesis
    if run.status != "completed" or thesis is None:
        return run.expect == "unsupported_filer"
    consensus = thesis.market_expectations.consensus
    has_10k = thesis.data_coverage.latest_10k.status != "unavailable"
    return {
        "complete": has_10k and bool(consensus),
        "thin_coverage": has_10k and bool(consensus),
        "no_coverage": has_10k and not consensus,
        "unsupported_filer": not has_10k,
    }[run.expect]


def check_run(run: RunArtifact, *, min_analysts: int = 3) -> RunBehaviour:
    result = RunBehaviour(
        ticker=run.ticker,
        expect=run.expect,
        status=run.status,
        error=run.error,
        seconds=run.seconds,
        notes_by_category=dict(Counter(categorize(n) for n in run.dropped_claims)),
        path_ok=expected_path(run),
    )
    thesis = run.thesis
    if run.status != "completed" or thesis is None:
        return result
    violations = result.violations

    try:
        StockAssetThesis.model_validate(thesis.model_dump(mode="json"))
        contract = True
    except ValueError as exc:
        contract = False
        violations.append(f"contract: {exc}")

    market = thesis.market_expectations
    stances = thesis.short_thesis_overview.stances
    sourced = {
        r.evidence_id
        for r in thesis.sources_and_evidence
        if r.kind in ("filing", "company_fact")
    }
    unsourced = [
        s.item
        for s in stances
        if s.stance != "unclear"
        and not set(s.reasoning.evidence_ids) & sourced
        and not any(signal.reading == s.stance for signal in s.signals)
    ]
    thin = [
        s.item
        for s in stances
        if s.consensus.analysts < min_analysts and s.stance != "unclear"
    ]
    claims = extract_claims(run)
    texts = [claim.text for claim in claims]
    valuation_words = [t for t in texts if _VALUATION_WORDS.search(t)]
    analyst_reasons = [t for t in texts if _ANALYST_REASONS.search(t)]
    violations += [f"unsourced stance: {item}" for item in unsourced]
    violations += [f"stance on thin coverage: {item}" for item in thin]
    violations += [f"valuation word: {t[:120]}" for t in valuation_words]
    violations += [f"analysts' reasons: {t[:120]}" for t in analyst_reasons]

    result.invariants = {
        "contract_valid": contract,
        "inputs_frozen": run.inputs_fingerprint is not None
        and run.inputs_fingerprint == run.frozen_fingerprint,
        "one_stance_per_figure": [s.item for s in stances]
        == [f.item for f in market.consensus],
        "stances_sourced": not unsourced,
        "thin_coverage_unclear": not thin,
        "no_valuation_words": not valuation_words,
        "no_analyst_reasons": not analyst_reasons,
    }

    items = {f.item for f in market.consensus}
    risks = thesis.thesis_risks_and_invalidation.risks
    catalysts = [
        c for c in thesis.current_catalysts if c.title != SCHEDULED_EARNINGS_TITLE
    ]
    signals = [s for r in risks for s in r.invalidation_signals]
    eight_k = [s for s in signals if s.where.form == "8-K"]
    result.counts = {
        "consensus_items": len(items),
        "stances_downgraded": sum(s.check.status == "downgraded" for s in stances),
        "catalysts": len(catalysts),
        "catalysts_unlinked": sum(not c.linked_items for c in catalysts),
        "risks": len(risks),
        # Linking every item is the lazy answer; a real risk rarely moves all four.
        "risks_linking_all_items": sum(
            len(items) > 1 and items <= set(r.affected_items) for r in risks
        ),
        "signals": len(signals),
        "signals_8k": len(eight_k),
        "signals_8k_valid_item": sum(
            (s.where.item or "") in EIGHT_K_ITEMS for s in eight_k
        ),
        "guidance_items": len(market.guidance),
        "guidance_with_numbers": sum(
            g.low is not None or g.high is not None for g in market.guidance
        ),
        "claims": len(texts),
        # Uncited claims are judged unsupported unless they state no fact (E2).
        "claims_uncited": sum(not claim.evidence_ids for claim in claims),
        "dropped_notes": len(run.dropped_claims),
    }
    result.stances = {s.item: s.stance for s in stances}
    result.downgrade_reasons = [
        note
        for s in stances
        if s.check.status == "downgraded"
        for note in s.check.notes
    ]
    result.freshness = market.freshness.label
    return result


class BehaviourReport(BaseModel):
    runs: list[RunBehaviour]
    summary: dict[str, float | int | str]


def summarize(runs: list[RunBehaviour]) -> BehaviourReport:
    completed = [r for r in runs if r.status == "completed"]
    expected = [r for r in runs if r.expect != "unsupported_filer"]

    def rate(numerator: int, denominator: int) -> float:
        return round(numerator / denominator, 3) if denominator else 0.0

    def total(key: str) -> int:
        return sum(r.counts.get(key, 0) for r in completed)

    stance_values = Counter(v for r in completed for v in r.stances.values())
    invariant_names = sorted({k for r in completed for k in r.invariants})
    summary: dict[str, float | int | str] = {
        "runs": len(runs),
        "completed": len(completed),
        "completion_rate_expected_cases": rate(
            sum(r.status == "completed" for r in expected), len(expected)
        ),
        "expected_path_rate": rate(sum(r.path_ok for r in runs), len(runs)),
        "mean_seconds": round(mean(r.seconds for r in completed), 1)
        if completed
        else 0,
        **{
            f"invariant_{name}": rate(
                sum(r.invariants.get(name, False) for r in completed), len(completed)
            )
            for name in invariant_names
        },
        "stances_total": sum(stance_values.values()),
        **{f"stance_{k}": v for k, v in sorted(stance_values.items())},
        "stance_downgrade_rate": rate(
            total("stances_downgraded"), sum(stance_values.values())
        ),
        "risks_linking_all_items_rate": rate(
            total("risks_linking_all_items"), total("risks")
        ),
        "signals_8k_valid_item_rate": rate(
            total("signals_8k_valid_item"), total("signals_8k")
        ),
        "catalysts_unlinked_rate": rate(
            total("catalysts_unlinked"), total("catalysts")
        ),
        "mean_dropped_notes": round(
            mean(r.counts.get("dropped_notes", 0) for r in completed), 2
        )
        if completed
        else 0,
    }
    return BehaviourReport(runs=runs, summary=summary)


def render_markdown(report: BehaviourReport) -> str:
    lines = [
        "# E1 behaviour",
        "",
        "## Summary",
        "",
        "| Measure | Value |",
        "| --- | --- |",
    ]
    lines += [f"| {k} | {v} |" for k, v in report.summary.items()]
    lines += [
        "",
        "## Runs",
        "",
        "| Ticker | Expect | Status | Path ok | s | Stances | Freshness | "
        "Risks (all-items) | 8-K signals valid | Guidance | Drops | Violations |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in report.runs:
        c = r.counts
        stances = ", ".join(
            f"{k.replace('_year', '')}={v}" for k, v in r.stances.items()
        )
        lines.append(
            f"| {r.ticker} | {r.expect} | {r.status} | {'yes' if r.path_ok else 'NO'} "
            f"| {r.seconds:.0f} | "
            f"{stances or '-'} | {r.freshness or '-'} | "
            f"{c.get('risks', 0)} ({c.get('risks_linking_all_items', 0)}) | "
            f"{c.get('signals_8k_valid_item', 0)}/{c.get('signals_8k', 0)} | "
            f"{c.get('guidance_items', 0)} | {c.get('dropped_notes', 0)} | "
            f"{len(r.violations)} |"
        )
    lines += ["", "## Guard activity (dropped-claim notes by category)", ""]
    totals = Counter()
    for r in report.runs:
        totals.update(r.notes_by_category)
    lines += [f"- {k}: {v}" for k, v in totals.most_common()] or ["- (none)"]
    lines += ["", "## Failures and violations", ""]
    for r in report.runs:
        if r.error:
            lines.append(f"- **{r.ticker}** ({r.expect}) failed: {r.error[:300]}")
        lines += [f"- **{r.ticker}**: {v}" for v in r.violations]
        lines += [f"- {r.ticker} downgrade: {d}" for d in r.downgrade_reasons]
    return "\n".join(lines) + "\n"
