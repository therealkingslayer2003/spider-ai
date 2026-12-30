"""The fact sheet: every figure the model may use, as sentences code wrote.

A small model reads a table of raw amounts badly: it miscalculates growth, mixes
periods, and takes a write-down for a trend. So code does the comparison and
writes the sentence, and the model only explains it. Each sentence has an ``F``
number to cite.
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.domain.schemas.asset_thesis import FilingEvidence
from app.domain.schemas.economic_data import (
    BusinessLine,
    LineFigure,
    LineSource,
    PeerFigures,
    Span,
)
from app.workflows.asset_thesis.economic.filings import Passage
from app.workflows.asset_thesis.economic.references import ReferenceBook
from app.workflows.asset_thesis.economic.trends import Compared, Margin, Trends
from app.workflows.asset_thesis.economic.words import (
    against,
    fiscal_year,
    money,
    pace,
    per_share,
    points,
    quarter_name,
    rate,
    share,
)

_QUARTER = range(80, 101)
_YEAR_AGO = timedelta(days=364)
_WEEK = timedelta(days=8)
_SMALL = 0.005


@dataclass
class FactSheet:
    """Sentences by topic; each is ``(ref, text)``."""

    results: list[tuple[str, str]] = field(default_factory=list)
    tensions: list[tuple[str, str]] = field(default_factory=list)
    lines: list[tuple[str, str]] = field(default_factory=list)
    cash: list[tuple[str, str]] = field(default_factory=list)
    peers: list[tuple[str, str]] = field(default_factory=list)
    measures: list[tuple[str, str]] = field(default_factory=list)
    outlook: list[tuple[str, str]] = field(default_factory=list)
    leadership: list[tuple[str, str]] = field(default_factory=list)
    # The fact a reading about this topic must cite: "cash", "leadership".
    anchors: dict[str, str] = field(default_factory=dict)

    def render(self, *topics: str) -> str:
        names = {
            "results": "Results",
            "tensions": "Figures that point in different directions",
            "leadership": "Leadership changes the company reported",
            "lines": "Business lines",
            "cash": "Cash and debt",
            "peers": "Peers",
            "measures": "Measures the company reports",
            "outlook": "Management's outlook",
        }
        blocks = []
        for topic in topics or tuple(names):
            rows = getattr(self, topic)
            if rows:
                text = "\n".join(f"- {ref}: {sentence}" for ref, sentence in rows)
                blocks.append(f"{names[topic]}\n{text}")
        return "\n\n".join(blocks)


@dataclass(frozen=True)
class LinePoint:
    """A business line in one quarter or year, against a year earlier."""

    line: BusinessLine
    now: LineFigure
    before: LineFigure | None
    source: LineSource

    @property
    def growth(self) -> float | None:
        if self.before is None or self.before.value <= 0:
            return None
        return self.now.value / self.before.value - 1


class SheetBuilder:
    def __init__(
        self,
        trends: Trends,
        book: ReferenceBook,
        *,
        lines: LineSource | None,
        prior_lines: LineSource | None,
        annual_lines: LineSource | None,
        retrieved_at,
    ) -> None:
        self.trends = trends
        self.history = trends.history
        self.lines = lines
        self.prior_lines = prior_lines
        self.annual_lines = annual_lines
        self._book = book
        self._retrieved_at = retrieved_at
        self._records = {r.evidence_id: r for r in self.history.evidence}
        self._records |= {
            c.evidence.evidence_id: c.evidence for c in trends.stated_costs
        }
        self.anchors: dict[str, str] = {}

    def build(self, peers: list[PeerFigures]) -> FactSheet:
        sheet = FactSheet()
        sheet.results = self._results()
        sheet.lines = self._lines()
        sheet.cash = self._cash()
        sheet.peers = self._peers(peers)
        sheet.tensions = self._tensions()
        sheet.anchors = self.anchors
        return sheet

    # -- results ---------------------------------------------------------------

    def _results(self) -> list[tuple[str, str]]:
        rows = []
        profit = self.profit_word
        years = self.history.year_ends
        yearly = []
        ids: list[str] = []
        for end in reversed(years):
            figure = self.history.get("revenue", "year", end)
            if figure is None:
                continue
            pair = self.trends.compared("revenue", "year", end)
            growth = f" ({rate(pair.growth)})" if pair and pair.growth else ""
            yearly.append(f"{fiscal_year(end)} {money(figure.value)}{growth}")
            ids += figure.evidence_ids
        if yearly:
            note = (
                " These years still include a business the company has since sold "
                "or stopped counting, so do not compare them with recent quarters."
                if self._years_on_old_basis()
                else ""
            )
            rows.append(self._fact(f"Revenue by year: {'; '.join(yearly)}.{note}", ids))
        rows += self._recent_growth("revenue", "Revenue")
        quarters = self.trends.quarterly_growth("revenue", 6)
        if len(quarters) > 1:
            text = "; ".join(
                f"{self.quarter(q.now.end)} {rate(q.growth or 0)}"
                for q in reversed(quarters)
            )
            extra = [q for q in quarters if abs(q.extra_days) > 5]
            note = (
                f" {self.quarter(extra[0].now.end)} had {extra[0].extra_days:+d} days "
                "against the year before."
                if extra
                else ""
            )
            rows.append(
                self._fact(
                    "Revenue growth by quarter, each against the same quarter a year "
                    f"earlier: {text}.{note}",
                    [e for q in quarters for e in _ids(q)],
                )
            )
        margins = [
            m for end in reversed(years) if (m := self.trends.margin("year", end))
        ]
        if margins:
            text = "; ".join(
                f"{fiscal_year(m.period.end)} {share(m.reported)}"
                + (
                    f" ({share(m.without_one_offs)} without special costs)"
                    if m.one_off > _SMALL * m.revenue
                    else ""
                )
                for m in margins
            )
            rows.append(
                self._fact(
                    f"{profit.capitalize()} as a share of revenue, by year: {text}.",
                    [e for m in margins for e in m.evidence_ids],
                )
            )
        for span, end in self._recent_spans():
            row = self._margin_change(span, end, profit)
            if row:
                rows.append(row)
        rows += self._sold_basis()
        rows += self._yardstick()
        rows += self._costs()
        rows += self._per_share()
        return rows

    def _recent_spans(self) -> list[tuple[Span, date | None]]:
        spans: list[tuple[Span, date | None]] = []
        if self.trends.recent_span == "year_to_date":
            spans.append(("year_to_date", self.trends.latest))
        spans.append(("quarter", self.trends.latest))
        return spans

    def _recent_growth(self, metric: str, name: str) -> list[tuple[str, str]]:
        rows = []
        for span, end in self._recent_spans():
            pair = self.trends.compared(metric, span, end)
            if pair is None:
                continue
            rows.append(
                self._fact(
                    f"{name} in {self.period(span, pair.now.end)}: "
                    f"{money(pair.now.value)}, {_change(pair)}.",
                    _ids(pair),
                )
            )
        return rows

    def _margin_change(self, span, end, profit: str) -> tuple[str, str] | None:
        now = self.trends.margin(span, end)
        before = self.trends.margin(span, now.period.end - _YEAR_AGO) if now else None
        if now is None or before is None:
            return None
        if now.period.old_basis != before.period.old_basis:
            return None
        text = (
            f"{profit.capitalize()} in {self.period(span, now.period.end)}: "
            f"{money(now.profit)}, {share(now.reported)} of revenue, against "
            f"{share(before.reported)} a year earlier."
        )
        if max(now.one_off / now.revenue, before.one_off / before.revenue) > _SMALL:
            change = now.without_one_offs - before.without_one_offs
            text += (
                f" It is after special costs (restructuring, write-downs, legal) of "
                f"{money(now.one_off)} now and {_or_none(before.one_off)} then"
                f"{self._named(now)}. Without them: {share(now.without_one_offs)} "
                f"against {share(before.without_one_offs)}, {points(change)}. A "
                "business line's profit may carry the same costs."
            )
        return self._fact(text, [*now.evidence_ids, *before.evidence_ids])

    def _named(self, margin: Margin) -> str:
        names = [
            c.name
            for c in self.trends.stated_costs
            if c.evidence.evidence_id in margin.evidence_ids
        ]
        return f"; now: {', '.join(names)}" if names else ""

    def _sold_basis(self) -> list[tuple[str, str]]:
        """A model credits a margin gain to a sale the figures already leave out."""
        span, end = self.trends.recent_span, self.trends.recent_end
        pair = self.trends.compared("revenue", span, end)
        if not self.sold_business or pair is None:
            return []
        if pair.now.old_basis or pair.before.old_basis:
            return []
        return [
            self._fact(
                "The company sold a business. Revenue, costs, and margins for "
                f"{self.period(span, pair.now.end)} and a year earlier both leave it "
                "out, so no change between them comes from the sale. The sale shows "
                "in net income (as discontinued operations) and in cash.",
                _ids(pair),
            )
        ]

    def _yardstick(self) -> list[tuple[str, str]]:
        """Lets the reader size a lawsuit or a deal without any arithmetic."""
        amounts, ids = [], []
        for metric, name in (
            ("revenue", "revenue"),
            (self.trends.profit, self.profit_word),
            ("operating_cash_flow", "cash from operations"),
        ):
            last = self.history.series(metric, "quarter")[:4]
            if len(last) < 4 or len({f.old_basis for f in last}) > 1:
                continue
            amounts.append(f"{name} {money(sum(f.value for f in last))}")
            ids += [e for f in last for e in f.evidence_ids]
        if not amounts:
            return []
        return [
            self._fact(
                f"To judge the size of a deal, fine, or commitment: in the last twelve "
                f"months {', '.join(amounts)}.",
                ids,
            )
        ]

    def _costs(self) -> list[tuple[str, str]]:
        rows = []
        span, end = self._recent_spans()[-1]
        revenue = self.trends.compared("revenue", span, end)
        gross = self.trends.compared("gross_profit", span, end)
        if revenue and gross:
            now = gross.now.value / revenue.now.value
            before = gross.before.value / revenue.before.value
            rows.append(
                self._fact(
                    f"Gross margin (revenue left after direct costs) in "
                    f"{self.period(span, gross.now.end)}: {share(now)}, against "
                    f"{share(before)} a year earlier.",
                    [*_ids(gross), *_ids(revenue)],
                )
            )
        for metric, name in (
            ("marketing", "Marketing spending"),
            ("research_and_development", "Research and development spending"),
        ):
            pair = self.trends.compared(metric, span, end)
            if (
                pair
                and pair.growth is not None
                and revenue
                and revenue.growth is not None
            ):
                rows.append(
                    self._fact(
                        f"{name} in {self.period(span, pair.now.end)}: "
                        f"{money(pair.now.value)}, {rate(pair.growth)}, "
                        f"{against(pair.growth, revenue.growth)} revenue "
                        f"({rate(revenue.growth)}).",
                        [*_ids(pair), *_ids(revenue)],
                    )
                )
        return rows

    def _per_share(self) -> list[tuple[str, str]]:
        rows = []
        span, end = self._recent_spans()[0]
        pair = self.trends.compared("eps_diluted", span, end)
        if pair:
            text = (
                f"Earnings per share in {self.period(span, pair.now.end)}: "
                f"{per_share(pair.now.value)}, against {per_share(pair.before.value)} "
                "a year earlier."
            )
            ids = _ids(pair)
            ongoing = self.trends.compared("continuing_eps", span, end)
            if ongoing and abs(ongoing.now.value - pair.now.value) > 0.01:
                text += (
                    " Without businesses it no longer owns: "
                    f"{per_share(ongoing.now.value)} against "
                    f"{per_share(ongoing.before.value)}."
                )
                ids += _ids(ongoing)
            rows.append(self._fact(text, ids))
        shares = self.trends.compared("diluted_shares", span, end)
        if shares and shares.growth is not None and abs(shares.growth) >= _SMALL:
            rows.append(
                self._fact(
                    f"Average share count in {self.period(span, shares.now.end)}: "
                    f"{rate(shares.growth)} from a year earlier.",
                    _ids(shares),
                )
            )
        return rows

    # -- business lines --------------------------------------------------------

    def line_points(self, source: LineSource | None, days: range) -> list[LinePoint]:
        """The newest period of the given length, with the year before."""
        if source is None:
            return []
        result = []
        for line in source.lines:
            revenue = [
                f for f in line.figures if f.metric == "revenue" and f.days in days
            ]
            if not revenue:
                continue
            now = max(revenue, key=lambda f: f.end)
            result.append(LinePoint(line, now, _year_before(revenue, now), source))
        return result

    def _lines(self) -> list[tuple[str, str]]:
        rows = []
        for source, days in (
            (self.annual_lines, range(350, 381)),
            (self.lines, _QUARTER),
        ):
            rows += self._line_table(source, days)
        return rows

    def _line_table(self, source, days: range) -> list[tuple[str, str]]:
        found = self.line_points(source, days)
        total = sum(p.now.value for p in found if p.line.main)
        if not found or total <= 0:
            return []
        rows = []
        period = self.span_name(found[0].now)
        overlap = self._internal_sales(found, total)
        for point in found:
            if not point.line.main and abs(point.now.value) < 0.01 * total:
                continue
            prior = self.prior_growth(point)
            text = f"{point.line.name} in {period}: revenue {money(point.now.value)}"
            if point.growth is not None:
                text += f", {rate(point.growth)} from a year earlier"
                if prior is not None:
                    text += (
                        f" ({rate(prior.growth or 0)} the quarter before, so "
                        f"{pace(point.growth, prior.growth or 0)})"
                    )
            text += (
                f", {share(point.now.value / total)} of all lines"
                if point.line.main
                else ", part of another line or too small to count"
            )
            if point.line.main and overlap:
                text += overlap
            text += self._line_profit(point)
            sources = [point.source, *([prior.source] if prior else [])]
            rows.append(
                self._fact(f"{text}.", [], [self._line_evidence(x) for x in sources])
            )
        mains = [p for p in found if p.line.main and p.before is not None]
        added = sum(p.now.value - p.before.value for p in mains)  # type: ignore[union-attr]
        if len(mains) > 1 and added > 0 and days is _QUARTER:
            parts = "; ".join(
                f"{p.line.name} {money(p.now.value - p.before.value)}"  # type: ignore[union-attr]
                for p in mains
            )
            rows.append(
                self._fact(
                    f"Where the change in revenue came from in {period}, against a "
                    f"year earlier: {parts}."
                    + (" Sales between the lines are included." if overlap else ""),
                    [],
                    [self._line_evidence(mains[0].source)],
                )
            )
        return rows

    def _line_profit(self, point: LinePoint) -> str:
        profits = [f for f in point.line.figures if f.metric == "profit"]
        now = next((f for f in profits if _same(f, point.now)), None)
        if now is None:
            return ""
        word = (
            "operating profit"
            if point.source.profit_concept == "OperatingIncomeLoss"
            else "net profit"
        )
        before = _year_before(profits, now)
        then = f" (a year earlier {money(before.value)})" if before else ""
        return f"; {word} {money(now.value)}{then}"

    def prior_growth(self, point: LinePoint) -> LinePoint | None:
        """The same line one report earlier; a slowdown shows here first."""
        if point.now.days not in _QUARTER:
            return None
        earlier = self.line_points(self.prior_lines, _QUARTER)
        return next(
            (
                p
                for p in earlier
                if p.line.key == point.line.key
                and p.growth is not None
                and p.now.end < point.now.end
            ),
            None,
        )

    def _line_evidence(self, source: LineSource) -> FilingEvidence:
        return FilingEvidence(
            evidence_id=f"sec-lines:{source.accession_number}",
            url=source.url,
            retrieved_at=self._retrieved_at,
            form=source.form,
            accession_number=source.accession_number,
            filed_on=source.filed_on,
            passage_locator="Inline XBRL figures by business line",
        )

    # -- cash ------------------------------------------------------------------

    def _cash(self) -> list[tuple[str, str]]:
        rows = []
        span, end = self.trends.recent_span, self.trends.recent_end
        get = self.history.get
        flow = self.trends.compared("operating_cash_flow", span, end)
        spent = get("capital_spending", span, end)
        if flow:
            text = (
                f"Cash from operations in {self.period(span, flow.now.end)}: "
                f"{money(flow.now.value)}, {_change(flow)}."
            )
            ids = _ids(flow)
            if spent:
                free = flow.now.value - spent.value
                text += (
                    f" After paying {money(spent.value)} of capital spending, "
                    f"{money(free)} was left."
                )
                ids += spent.evidence_ids
            rows.append(self._fact(text, ids))
            paid = [
                (name, figure)
                for metric, name in (
                    ("buybacks", "buybacks"),
                    ("dividends", "dividends"),
                    ("acquisitions", "acquisitions"),
                )
                if (figure := get(metric, span, end)) and figure.value > 0
            ]
            if paid:
                total = sum(f.value for _, f in paid)
                parts = ", ".join(f"{money(f.value)} on {name}" for name, f in paid)
                left = flow.now.value - (spent.value if spent else 0)
                text = f"In the same period it spent {parts}"
                text += f" ({money(total)} together)" if len(paid) > 1 else ""
                if total > left:
                    text += ", more than the cash left after capital spending"
                rows.append(
                    self._fact(f"{text}.", [e for _, f in paid for e in f.evidence_ids])
                )
        flows = self._sources_and_uses(span, end)
        rows += flows
        self.anchors.update({"cash": flows[0][0]} if flows else {})
        balances = []
        ids = []
        for metric, name in (
            ("cash", "cash"),
            ("short_term_investments", "short-term investments"),
            ("debt_due_within_year", "debt due within a year"),
            ("long_term_debt", "long-term debt"),
        ):
            now = get(metric, "instant", self.trends.latest)
            before = get(metric, "instant", self.trends.year_end)
            if now:
                then = (
                    f" ({money(before.value)} at the end of {fiscal_year(before.end)})"
                    if before and before.end != now.end
                    else ""
                )
                balances.append(f"{name} {money(now.value)}{then}")
                ids += now.evidence_ids + (before.evidence_ids if before else [])
        if balances and self.trends.latest:
            rows.append(
                self._fact(f"On {self.trends.latest}: {'; '.join(balances)}.", ids)
            )
        stock = get("inventory", "instant", self.trends.latest)
        opening = get("inventory", "instant", self.trends.year_end)
        if stock and opening and opening.value > 0 and stock.end != opening.end:
            rows.append(
                self._fact(
                    f"Inventory: {money(stock.value)}, "
                    f"{rate(stock.value / opening.value - 1)} since the end of "
                    f"{fiscal_year(opening.end)}.",
                    [*stock.evidence_ids, *opening.evidence_ids],
                )
            )
        return rows

    def _sources_and_uses(self, span: Span, end: date | None) -> list[tuple[str, str]]:
        """Every large flow in one sentence, so cash is not read from one line.

        A model told that buybacks exceed free cash flow calls cash short, while
        the sale of a business brought in more than both.
        """
        get = self.history.get
        flows = {
            metric: figure
            for metric in (
                "operating_cash_flow",
                "business_sales",
                "sold_business_investing",
                "debt_raised",
                "capital_spending",
                "buybacks",
                "dividends",
                "acquisitions",
                "debt_repaid",
            )
            if (figure := get(metric, span, end)) and abs(figure.value) > 0
        }
        flow = flows.get("operating_cash_flow")
        if flow is None:
            return []
        names = {
            "operating_cash_flow": "operations",
            "business_sales": "selling businesses",
            "sold_business_investing": "the investing cash of businesses since "
            "sold, sale price included",
            "debt_raised": "new borrowing",
            "capital_spending": "capital spending",
            "buybacks": "buybacks",
            "dividends": "dividends",
            "acquisitions": "acquisitions",
            "debt_repaid": "repaying debt",
        }
        uses = {"capital_spending", "buybacks", "dividends", "acquisitions"}
        uses.add("debt_repaid")
        came = [(m, f) for m, f in flows.items() if m not in uses and f.value > 0]
        went = [(m, f) for m, f in flows.items() if m in uses]
        went += [(m, f) for m, f in flows.items() if m not in uses and f.value < 0]
        if len(came) < 2 and not went:
            return []
        text = f"Where cash came from and went in {self.period(span, flow.end)}: "
        text += "in, " + ", ".join(f"{money(f.value)} from {names[m]}" for m, f in came)
        if went:
            text += "; out, " + ", ".join(
                f"{money(abs(f.value))} on {names[m]}" for m, f in went
            )
        text += "."
        ids = [e for f in flows.values() for e in f.evidence_ids]
        held = self._held(self.trends.latest), self._held(self.trends.year_end)
        if held[0] and held[1] and self.trends.year_end != self.trends.latest:
            text += (
                f" Cash and short-term investments went from {money(held[1][0])} at "
                f"the end of {fiscal_year(self.trends.year_end)} to "
                f"{money(held[0][0])} on {self.trends.latest}."
            )
            ids += held[0][1] + held[1][1]
        text += (
            " Buying and selling investments only moves cash into or out of "
            "securities and is left out here."
        )
        return [self._fact(text, ids)]

    def leadership(self, events: list[Passage]) -> list[tuple[str, str]]:
        """Officer changes in filing order, with the reasons the filings give.

        Events arrive gravest first, so a model reads a reinstatement before the
        resignation it undoes, or misses why someone left.
        """
        filings: dict[str, list[Passage]] = {}
        for passage in events:
            filings.setdefault(passage.evidence.evidence_id, []).append(passage)
        told = []
        sources = []
        for group in sorted(filings.values(), key=lambda g: g[0].evidence.filed_on):
            text = " ".join(p.text for p in group)
            if "5.02" not in text[:400]:
                continue
            said = [
                _short(s)
                for s in _SENTENCE.split(text.replace("\n", " "))
                if _OFFICER.search(s) and not _heading(s)
            ][:3]
            if said:
                told.append(f"{group[0].evidence.filed_on} 8-K: {' '.join(said)}")
                sources.append(group[0].evidence)
        if not told:
            return []
        text = (
            "Leadership changes in the company's 8-K filings, oldest first; the last "
            f"one shows who holds each role now. {' '.join(told)}"
        )
        return [(self._book.figure(text, sources), text)]

    def _held(self, on: date | None) -> tuple[float, list[str]] | None:
        if on is None:
            return None
        cash = self.history.get("cash", "instant", on)
        if cash is None:
            return None
        invested = self.history.get("short_term_investments", "instant", on)
        total = cash.value + (invested.value if invested else 0)
        return total, cash.evidence_ids + (invested.evidence_ids if invested else [])

    # -- peers -----------------------------------------------------------------

    def _peers(self, peers: list[PeerFigures]) -> list[tuple[str, str]]:
        rows = []
        own = self._own_year() if peers else None
        if own is not None:
            rows.append(own)
        for peer in peers:
            text = f"{peer.name} ({peer.ticker}), twelve months to {peer.period_end}: "
            text += f"revenue {money(peer.revenue)}"
            if peer.revenue_growth is not None:
                text += f", {rate(peer.revenue_growth)}"
            if peer.profit_margin is not None:
                text += f"; {self.profit_word} {share(peer.profit_margin)} of revenue"
            rows.append((self._book.figure(f"{text}.", peer.evidence), f"{text}."))
        return rows

    def _own_year(self) -> tuple[str, str] | None:
        """The company over the same twelve months as its peers, not one quarter."""
        latest = self.trends.latest
        if latest is None:
            return None
        revenue = [
            f for f in self.history.series("revenue", "quarter") if f.end <= latest
        ][:8]
        profit = {f.end: f for f in self.history.series(self.trends.profit, "quarter")}
        last = revenue[:4]
        if len(last) < 4 or len({f.old_basis for f in last}) > 1:
            return None
        if any(f.end not in profit for f in last):
            return None
        total = sum(f.value for f in last)
        if total <= 0:
            return None
        text = f"This company, twelve months to {last[0].end}: revenue {money(total)}"
        ids = [e for f in last for e in f.evidence_ids]
        earlier = revenue[4:]
        if len(earlier) == 4 and len({f.old_basis for f in revenue}) == 1:
            text += f", {rate(total / sum(f.value for f in earlier) - 1)}"
            ids += [e for f in earlier for e in f.evidence_ids]
        earned = sum(profit[f.end].value for f in last)
        ids += [e for f in last for e in profit[f.end].evidence_ids]
        text += f"; {self.profit_word} {share(earned / total)} of revenue."
        return self._fact(text, ids)

    def _internal_sales(self, points: list[LinePoint], total: float) -> str:
        """Lines that sell to each other add up to more than the company."""
        span: Span = "quarter" if points[0].now.days in _QUARTER else "year"
        revenue = self.history.get("revenue", span, points[0].now.end)
        if revenue is None or total <= 1.02 * revenue.value:
            return ""
        return (
            f" (the lines sell to each other and add up to {money(total)}, more than "
            f"the company's {money(revenue.value)})"
        )

    # -- tensions --------------------------------------------------------------

    def _tensions(self) -> list[tuple[str, str]]:
        """Pairs a reader would question; left alone, a model rarely notices."""
        rows = []
        span, end = self.trends.recent_span, self.trends.recent_end
        margin = self.trends.margin(span, end)
        before = self.trends.margin(span, end - _YEAR_AGO) if end else None
        flow = self.trends.compared("operating_cash_flow", span, end)
        eps = self.history.get("eps_diluted", span, end)
        period = self.period(span, end) if end else ""
        if margin and before and flow and flow.growth is not None:
            up, cash_up = margin.profit > before.profit, flow.growth > 0
            moved_much = abs(margin.profit - before.profit) > 0.03 * abs(before.profit)
            special = (
                f" The profit is after {money(margin.one_off)} of special costs, "
                "which are not always paid in the same period."
                if margin.one_off > _SMALL * margin.revenue
                else ""
            )
            if up != cash_up and moved_much and abs(flow.growth) > 0.03:
                rows.append(
                    self._fact(
                        f"In {period} {self.profit_word} "
                        f"{'rose' if up else 'fell'} to {money(margin.profit)} from "
                        f"{money(before.profit)}, but cash from operations "
                        f"{'rose' if cash_up else 'fell'} {share(abs(flow.growth))}."
                        f"{special}",
                        [*margin.evidence_ids, *before.evidence_ids, *_ids(flow)],
                    )
                )
        if margin and eps and (margin.profit > 0) != (eps.value > 0):
            rows.append(
                self._fact(
                    f"In {period} {self.profit_word} was {money(margin.profit)}, but "
                    f"earnings per share were {per_share(eps.value)}.",
                    [*margin.evidence_ids, *eps.evidence_ids],
                )
            )
        rows += self._quarter_steps()
        return rows

    def _quarter_steps(self) -> list[tuple[str, str]]:
        """A year-on-year rise can hide a quarter weaker than the one before."""
        rows = []
        latest = self.trends.latest
        if latest is None:
            return rows
        for metric, name in (
            ("revenue", "revenue"),
            (self.trends.profit, self.profit_word),
        ):
            pair = self.trends.compared(metric, "quarter", latest)
            last = self.history.get(metric, "quarter", latest - timedelta(days=91))
            if pair is None or pair.growth is None or last is None or last.value <= 0:
                continue
            step = pair.now.value / last.value - 1
            if (
                pair.growth > 0.03
                and step < -0.03
                and last.old_basis == (pair.now.old_basis)
            ):
                rows.append(
                    self._fact(
                        f"{name.capitalize()} in {self.quarter(latest)} was "
                        f"{share(pair.growth)} above a year earlier but "
                        f"{share(-step)} below {self.quarter(last.end)} "
                        f"({money(last.value)}).",
                        [*_ids(pair), *last.evidence_ids],
                    )
                )
        return rows

    # -- words -----------------------------------------------------------------

    @property
    def profit_word(self) -> str:
        return (
            "operating profit"
            if self.trends.profit == "operating_income"
            else "profit before tax"
        )

    def quarter(self, end: date) -> str:
        return (
            quarter_name(end, self.trends.year_end)
            if self.trends.year_end
            else str(end)
        )

    def period(self, span: Span, end: date) -> str:
        if span == "year":
            return fiscal_year(end)
        if span == "quarter":
            return self.quarter(end)
        start = self.trends.year_end
        months = round((end - start).days / 30.4) if start else 0
        return f"the first {months} months of {self.quarter(end).split()[-1]}"

    def span_name(self, figure: LineFigure) -> str:
        if figure.days in _QUARTER:
            return self.period("quarter", figure.end)
        return self.period("year" if figure.days > 340 else "year_to_date", figure.end)

    @property
    def sold_business(self) -> bool:
        """Net income differs from income of the business still owned.

        Cash flows are not restated when a business is sold; income is.
        """
        trends = self.trends
        net = self.history.get("net_income", trends.recent_span, trends.recent_end)
        ongoing = self.history.get(
            "continuing_income", trends.recent_span, trends.recent_end
        )
        return bool(
            net
            and ongoing
            and abs(net.value - ongoing.value) > 0.01 * abs(ongoing.value)
        )

    def _years_on_old_basis(self) -> bool:
        years = self.history.series("revenue", "year")[:1]
        recent = self.history.series("revenue", "quarter")[:1]
        return bool(years and recent and years[0].old_basis and not recent[0].old_basis)

    def _fact(self, text: str, ids: list[str], extra=()) -> tuple[str, str]:
        records = [self._records[e] for e in dict.fromkeys(ids)]
        return self._book.figure(text, [*records, *extra]), text


_SENTENCE = re.compile(r"(?<=[.;])\s+(?=[A-Z])")
_OFFICER = re.compile(
    r"\b(?:resign\w*|reinstat\w*|appoint\w*|interim|terminat\w*|retire\w*|"
    r"depart\w*|step(?:s|ped)? down|succeed\w*|due to|named)\b",
    re.IGNORECASE,
)
_SAID_CHARS = 260


def _heading(sentence: str) -> bool:
    """ "Item 5.02. Departure of Directors or Certain Officers;" names no one."""
    if sentence.lstrip().lower().startswith("item "):
        return True
    return not re.search(r"\b[a-z][a-z'’-]{3,}\b", sentence)


def _short(sentence: str) -> str:
    sentence = " ".join(sentence.split())
    if len(sentence) <= _SAID_CHARS:
        return sentence
    return sentence[:_SAID_CHARS].rsplit(" ", 1)[0] + " ..."


def _ids(pair: Compared) -> list[str]:
    return [*pair.now.evidence_ids, *pair.before.evidence_ids]


def _or_none(cost: float) -> str:
    return money(cost) if cost else "none"


def _change(pair: Compared) -> str:
    if pair.growth is None:
        return f"against {money(pair.before.value)} a year earlier"
    return f"{rate(pair.growth)} from {money(pair.before.value)} a year earlier"


def _same(a: LineFigure, b: LineFigure) -> bool:
    return (a.start, a.end) == (b.start, b.end)


def _year_before(figures: list[LineFigure], now: LineFigure) -> LineFigure | None:
    return next(
        (
            f
            for f in figures
            if abs(f.end - (now.end - _YEAR_AGO)) <= _WEEK
            and abs(f.days - now.days) < 10
        ),
        None,
    )
