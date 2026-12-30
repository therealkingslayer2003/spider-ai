"""Which kind of stock this is, decided by its own numbers.

The label picks the questions worth asking: a cyclical company's record quarter
means something else than a steady company's. Rules are tried in order, because
a loss matters more than fast growth, and a cycle more than one good year.
"""

from dataclasses import dataclass

from app.domain.schemas.economic_thesis import StockLabel
from app.workflows.asset_thesis.economic.trends import Trends
from app.workflows.asset_thesis.economic.words import fiscal_year, money, rate, share

_DISTORTION = 0.05


@dataclass(frozen=True)
class LabelPolicy:
    fast_growth: float
    cyclical_drop: float


def stock_label(trends: Trends, policy: LabelPolicy) -> StockLabel:
    distortion = _distortion(trends)

    def label(kind, reason) -> StockLabel:
        return StockLabel(type=kind, reason=reason, distortion=distortion)

    history = trends.history
    recent = trends.margin(trends.recent_span, trends.recent_end)
    years = [m for end in history.year_ends if (m := trends.margin("year", end))]
    if recent is not None and recent.without_one_offs < 0:
        return label(
            "loss_making",
            f"Before special costs it lost {money(-(recent.profit + recent.one_off))} "
            f"on {money(recent.revenue)} of revenue in the latest period.",
        )
    losses = [m for m in years[:2] if m.without_one_offs < 0]
    if losses:
        names = " and ".join(fiscal_year(m.period.end) for m in losses)
        return label(
            "recovering",
            f"It made a loss before special costs in {names} and a profit of "
            f"{share(recent.without_one_offs) if recent else 'some'} of revenue since.",
        )
    drops = []
    for end in history.year_ends:
        pair = trends.compared("revenue", "year", end)
        if pair and pair.growth is not None and pair.growth <= -policy.cyclical_drop:
            drops.append(f"{rate(pair.growth)} in {fiscal_year(pair.now.end)}")
    if drops:
        return label(
            "cyclical", f"Revenue moves with the cycle: it changed {', '.join(drops)}."
        )
    growth = trends.compared("revenue", trends.recent_span, trends.recent_end)
    if growth and growth.growth is not None and growth.growth >= policy.fast_growth:
        return label(
            "fast_grower",
            f"Revenue grew {share(growth.growth)} in the latest period, with no yearly "
            f"drop of {share(policy.cyclical_drop)} or more in the last five years.",
        )
    return label(
        "steady",
        "It is profitable, grows below "
        f"{share(policy.fast_growth)} a year, and had no yearly revenue drop of "
        f"{share(policy.cyclical_drop)} or more in the last five years.",
    )


def _distortion(trends: Trends) -> str | None:
    history, span, end = trends.history, trends.recent_span, trends.recent_end
    notes = []
    if any(f.old_basis for f in history.series("revenue", "quarter")[:5]):
        notes.append(
            "the company changed what it counts (for example, it sold a business), "
            "so full-year figures are not comparable with recent quarters"
        )
    net, ongoing = (
        history.get(m, span, end) for m in ("net_income", "continuing_income")
    )
    if (
        net
        and ongoing
        and abs(net.value - ongoing.value) > _DISTORTION * abs(ongoing.value)
    ):
        notes.append(
            f"net income of {money(net.value)} includes "
            f"{money(net.value - ongoing.value)} from businesses no longer owned"
        )
    recent = trends.margin(span, end)
    if recent and recent.one_off > _DISTORTION * abs(recent.profit):
        notes.append(f"profit is after {money(recent.one_off)} of special costs")
    if not notes:
        return None
    text = "; ".join(notes)
    return f"{text[0].upper()}{text[1:]}."
