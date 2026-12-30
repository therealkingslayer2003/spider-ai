"""Computed evidence for each consensus figure, and how it reads.

Next year has no results to compare, so a model left to itself called every
next-year figure unclear. The data does say something: the growth a forecast
assumes against recent growth, the margins an EPS forecast needs, and which way
analysts are moving it. Code computes these signals and states which way each one
reads; the model weighs them against catalysts and risks and takes the stance.
How many signals agree also caps the confidence the thesis may claim.

A reading describes one signal alone. It is never the stance.
"""

from dataclasses import dataclass
from typing import Literal

from app.domain.schemas.asset_thesis import (
    Confidence,
    ConsensusFigure,
    ConsensusSignal,
    StanceComparison,
    StanceItemId,
    ThesisFinancialInput,
)
from app.workflows.asset_thesis.consensus.comparison import guidance_line, pace_line
from app.workflows.asset_thesis.state import PreparedThesisData

Direction = Literal["above", "in_line", "below"]
_PACE = {"ahead": "above", "on_pace": "in_line", "behind": "below"}
_LEVELS: tuple[Confidence, ...] = ("low", "medium", "high")


@dataclass(frozen=True)
class SignalPolicy:
    min_revisions: int
    revision_balance: float
    max_growth_gap: float
    growth_tolerance: float
    margin_tolerance: float

    def __post_init__(self) -> None:
        rates = (
            self.revision_balance,
            self.max_growth_gap,
            self.growth_tolerance,
            self.margin_tolerance,
        )
        if self.min_revisions < 1 or not all(0 <= rate < 1 for rate in rates):
            raise ValueError("Signal policy values are out of range.")


def build_signals(
    prepared: PreparedThesisData,
    figures: list[ConsensusFigure],
    comparisons: dict[StanceItemId, StanceComparison],
    policy: SignalPolicy,
) -> dict[StanceItemId, list[ConsensusSignal]]:
    by_item = {figure.item: figure for figure in figures}
    signals = {}
    for figure in figures:
        comparison = comparisons.get(figure.item, StanceComparison())
        found = [
            _pace(prepared, figure, comparison, policy),
            _last_quarter(prepared, figure),
            _guidance(comparison),
            _growth_trend(prepared, figure, policy),
            _margin_support(prepared, figure, by_item.get("revenue_next_year"), policy),
            _revisions(prepared, figure, policy),
        ]
        signals[figure.item] = [signal for signal in found if signal is not None]
    return signals


def confidence_limit(stance: Direction, signals: list[ConsensusSignal]) -> Confidence:
    """The most confidence the computed signals can carry.

    high: at least two agree and none disagrees; medium: more agree than disagree;
    low: anything else, including a stance that rests on events alone.
    """
    readings = [signal.reading for signal in signals if signal.reading is not None]
    agree = sum(reading == stance for reading in readings)
    # "In line" stops short of a direction, so it does not contradict one.
    against = sum(
        reading != stance and (stance == "in_line" or reading != "in_line")
        for reading in readings
    )
    if agree >= 2 and not against:
        return "high"
    return "medium" if agree > against else "low"


def lower_confidence(first: Confidence, second: Confidence) -> Confidence:
    return _LEVELS[min(_LEVELS.index(first), _LEVELS.index(second))]


def _pace(
    prepared: PreparedThesisData,
    figure: ConsensusFigure,
    comparison: StanceComparison,
    policy: SignalPolicy,
) -> ConsensusSignal | None:
    if comparison.needed_growth is None:
        return None
    text = pace_line(comparison)
    if figure.item == "revenue_current_year" and prepared.financials is not None:
        quarter = _pair(prepared.financials.quarterly, "revenue")
        rate = _growth(quarter) if quarter else None
        if rate is not None and comparison.reported_growth is not None:
            text += (
                f" The latest quarter grew {rate:+.1%}: "
                f"{_tempo(rate, comparison.reported_growth, policy)}."
            )
    return ConsensusSignal(
        name="results_so_far",
        reading=_PACE.get(comparison.pace or ""),  # type: ignore[arg-type]
        text=text,
        evidence_ids=comparison.evidence_ids,
    )


def _guidance(comparison: StanceComparison) -> ConsensusSignal | None:
    text = guidance_line(comparison)
    if text is None:
        return None
    return ConsensusSignal(
        name="company_guidance",
        reading=comparison.guidance_reading,
        text=text,
        evidence_ids=comparison.evidence_ids,
    )


def _last_quarter(
    prepared: PreparedThesisData, figure: ConsensusFigure
) -> ConsensusSignal | None:
    """The amount still needed; a growth rate misleads after a weak quarter.

    It has no reading: many businesses are seasonal, so the last quarter need not
    look like the average one.
    """
    financials, expectations = prepared.financials, prepared.expectations
    if (
        figure.item != "eps_current_year"
        or financials is None
        or expectations is None
        or financials.restated_metrics
        or _months_reported(prepared) != 9
    ):
        return None
    estimates = {e.period: e for e in expectations.estimates if e.metric == "eps"}
    year, quarter = estimates.get("current_year"), estimates.get("current_quarter")
    if year is None or quarter is None or quarter.year_ago is None:
        return None
    done = year.average - quarter.average
    if done <= 0:
        return None
    return ConsensusSignal(
        name="last_quarter_needed",
        reading=None,
        text=(
            f"By analysts' own figures the first 9 months earned about ${done:,.2f} "
            f"per share, or ${done / 3:,.2f} a quarter. The consensus needs "
            f"${quarter.average:,.2f} in the last quarter; the same quarter last "
            f"year earned ${quarter.year_ago:,.2f}."
        ),
        evidence_ids=figure.evidence_ids,
    )


def _growth_trend(
    prepared: PreparedThesisData, figure: ConsensusFigure, policy: SignalPolicy
) -> ConsensusSignal | None:
    financials = prepared.financials
    if financials is None or figure.growth is None:
        return None
    so_far = _pair(financials.year_to_date, "revenue")
    # This year is compared with its own results, unless none is reported yet.
    if figure.item != "revenue_next_year" and (
        figure.item != "revenue_current_year" or so_far
    ):
        return None
    quarter = _pair(financials.quarterly, "revenue")
    recent: list[tuple[str, float, list[str]]] = []
    if so_far and (rate := _growth(so_far)) is not None:
        months = _months_reported(prepared)
        recent.append(
            (f"in the first {months} months of this year", rate, _ids(so_far))
        )
    if quarter and (rate := _growth(quarter)) is not None:
        recent.append(("in the latest quarter", rate, _ids(quarter)))
    if not recent:
        return None
    rates = [rate for _, rate, _ in recent]
    assumed = figure.growth
    history = ", and ".join(f"{rate:+.1%} {when}" for when, rate, _ in recent)
    if len(rates) == 2:
        history += f" ({_tempo(rates[1], rates[0], policy)})"
    below_recent = min(rates) - assumed
    above_recent = assumed - max(rates)
    reading: Direction | None = "in_line"
    if max(below_recent, above_recent) > policy.max_growth_gap:
        reading = None
        verdict = (
            "The gap is so wide that recent growth alone says little about next year."
        )
    elif below_recent > policy.growth_tolerance:
        reading = "above"
        verdict = (
            "The forecast already assumes growth slows; at the recent rate revenue "
            "comes in above it."
        )
    elif above_recent > policy.growth_tolerance:
        reading = "below"
        verdict = (
            "The forecast needs growth to speed up; at the recent rate revenue "
            "comes in below it."
        )
    else:
        verdict = "The forecast assumes growth much like the recent rate."
    return ConsensusSignal(
        name="growth_trend",
        reading=reading,
        text=(
            f"Analysts assume {assumed:+.1%} revenue growth in "
            f"FY{figure.fiscal_year}. Revenue grew {history}. {verdict}"
        ),
        evidence_ids=list(
            dict.fromkeys(
                [*(e for *_, ids in recent for e in ids), *figure.evidence_ids]
            )
        ),
    )


def _margin_support(
    prepared: PreparedThesisData,
    figure: ConsensusFigure,
    revenue: ConsensusFigure | None,
    policy: SignalPolicy,
) -> ConsensusSignal | None:
    """EPS growing faster than sales needs wider margins or fewer shares."""
    financials = prepared.financials
    if (
        figure.item != "eps_next_year"
        or figure.growth is None
        or revenue is None
        or revenue.growth is None
        or financials is None
    ):
        return None
    income = _pair(financials.quarterly, "operating_income")
    sales = _pair(financials.quarterly, "revenue")
    if not income or not sales or sales[0].value <= 0 or sales[1].value <= 0:
        return None
    margin, prior = (i.value / s.value for i, s in zip(income, sales, strict=True))
    lead = figure.growth - revenue.growth
    change = margin - prior
    needs = (
        "faster than"
        if lead > policy.growth_tolerance
        else "slower than"
        if lead < -policy.growth_tolerance
        else "in step with"
    )
    trend = (
        "rising"
        if change > policy.margin_tolerance
        else "falling"
        if change < -policy.margin_tolerance
        else "steady"
    )
    # A steady margin leaves a faster or slower EPS path to buybacks, tax and
    # interest, which this signal does not see.
    reading: Direction | None = {
        ("faster than", "rising"): "in_line",
        ("faster than", "falling"): "below",
        ("in step with", "rising"): "above",
        ("in step with", "steady"): "in_line",
        ("in step with", "falling"): "below",
        ("slower than", "rising"): "above",
        ("slower than", "falling"): "in_line",
    }.get((needs, trend))  # type: ignore[assignment]
    return ConsensusSignal(
        name="margin_support",
        reading=reading,
        text=(
            f"Analysts assume EPS grows {figure.growth:+.1%} and revenue "
            f"{revenue.growth:+.1%} in FY{figure.fiscal_year}, so earnings must grow "
            f"{needs} sales. The operating margin is {trend}: {margin:.1%} in the "
            f"latest quarter against {prior:.1%} a year earlier."
        ),
        evidence_ids=list(
            dict.fromkeys([*_ids(income), *_ids(sales), *figure.evidence_ids])
        ),
    )


def _revisions(
    prepared: PreparedThesisData, figure: ConsensusFigure, policy: SignalPolicy
) -> ConsensusSignal | None:
    """Estimate changes tend to continue in the same direction for a while."""
    expectations = prepared.expectations
    if expectations is None or not figure.item.startswith("eps"):
        return None
    period = figure.item.removeprefix("eps_")
    revisions = next((r for r in expectations.revisions if r.period == period), None)
    if revisions is None:
        return None
    up, down = revisions.up_30_days, revisions.down_30_days
    if up + down < policy.min_revisions:
        return None
    balance = (up - down) / (up + down)
    reading: Direction | None = (
        "above"
        if balance > policy.revision_balance
        else "below"
        if balance < -policy.revision_balance
        else None
    )
    return ConsensusSignal(
        name="estimate_revisions",
        reading=reading,
        text=(
            f"In the last 30 days {up} analysts raised their FY{figure.fiscal_year} "
            f"EPS estimate and {down} cut it."
            + (
                f" {'Raises' if balance > 0 else 'Cuts'} clearly lead, and estimate "
                "changes tend to continue in the same direction."
                if reading
                else ""
            )
        ),
        evidence_ids=figure.evidence_ids,
    )


def _tempo(latest: float, so_far: float, policy: SignalPolicy) -> str:
    """A model called 14.0% after 14.6% an acceleration."""
    if latest > so_far + policy.growth_tolerance:
        return "growth is picking up"
    if latest < so_far - policy.growth_tolerance:
        return "growth is slowing"
    return "growth is steady, neither speeding up nor slowing"


def _pair(
    items: list[ThesisFinancialInput], metric: str
) -> tuple[ThesisFinancialInput, ThesisFinancialInput] | None:
    """The latest period and the same period a year earlier."""
    found = sorted(
        (i for i in items if i.metric == metric and i.value is not None),
        key=lambda i: i.period_end,
        reverse=True,
    )
    return (found[0], found[1]) if len(found) == 2 else None


def _growth(pair: tuple[ThesisFinancialInput, ThesisFinancialInput]) -> float | None:
    current, prior = pair
    return current.value / prior.value - 1 if prior.value > 0 else None


def _ids(pair: tuple[ThesisFinancialInput, ThesisFinancialInput]) -> list[str]:
    return [e for item in pair for e in item.evidence_ids]


def _months_reported(prepared: PreparedThesisData) -> int | None:
    financials = prepared.financials
    pair = _pair(financials.year_to_date, "revenue") if financials else None
    if pair is None or pair[0].period_start is None:
        return None
    days = (pair[0].period_end - pair[0].period_start).days + 1
    return round(days / 30.4)
