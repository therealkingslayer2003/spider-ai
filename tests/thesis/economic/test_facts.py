"""Labels, the fact sheet, and the watch menu: every number comes from code."""

from dataclasses import replace
from datetime import date

from app.domain.schemas.economic_data import PeerFigures
from app.domain.schemas.economic_thesis import OutlookItem
from app.workflows.asset_thesis.economic.label import LabelPolicy, stock_label
from app.workflows.asset_thesis.economic.letter import LetterFigures, Measure, Outlook
from app.workflows.asset_thesis.economic.references import ReferenceBook
from app.workflows.asset_thesis.economic.sheet import SheetBuilder
from app.workflows.asset_thesis.economic.special_costs import (
    SpecialCostsDraft,
    special_cost_problems,
    special_costs,
)
from app.workflows.asset_thesis.economic.trends import Trends
from app.workflows.asset_thesis.economic.watch import (
    forecast_conflicts,
    next_report,
    watch_candidates,
)
from app.workflows.asset_thesis.economic.words import pace
from tests.thesis.economic.helpers import (
    AS_OF,
    QUARTERS,
    figure,
    history,
    line,
    lines,
    passage,
)

POLICY = LabelPolicy(fast_growth=0.2, cyclical_drop=0.1)


def _company(growth=1.1, *, profit=20, one_off=0, years=(100, 110)):
    """Revenue of 25 a quarter in 2025, ``growth`` times that in 2026."""
    figures = []
    for (q, y), end in QUARTERS.items():
        base = {2024: 23, 2025: 25, 2026: 25 * growth}[y]
        figures.append(figure("revenue", "quarter", end, base * 1e6))
        figures.append(figure("operating_income", "quarter", end, profit / 4 * 1e6))
    for y, value in zip((2024, 2025), years, strict=True):
        end = date(y, 12, 31)
        figures.append(figure("revenue", "year", end, value * 1e6))
        figures.append(figure("operating_income", "year", end, profit * 1e6))
    for y, value in ((2025, 75), (2026, 75 * growth)):
        end = date(y, 9, 30)
        figures.append(figure("revenue", "year_to_date", end, value * 1e6))
        figures.append(figure("operating_income", "year_to_date", end, profit * 1e6))
    if one_off:
        for span in ("quarter", "year_to_date"):
            figures.append(
                figure("restructuring", span, date(2026, 9, 30), one_off * 1e6)
            )
    return figures


def test_labels_follow_the_companys_own_numbers():
    def label(**kwargs):
        return stock_label(Trends(history(_company(**kwargs))), POLICY).type

    assert label() == "steady"
    assert label(growth=1.5) == "fast_grower"
    assert label(years=(130, 110)) == "cyclical"
    assert label(profit=-5) == "loss_making"


def test_one_bad_charge_does_not_make_a_company_loss_making():
    figures = _company(profit=-2, one_off=12)
    result = stock_label(Trends(history(figures)), POLICY)

    assert result.type == "recovering"
    assert "special costs" in (result.distortion or "")


def _builder(figures, **sources):
    sources = {"lines": None, "prior_lines": None, "annual_lines": None} | sources
    return SheetBuilder(
        Trends(history(figures)), ReferenceBook(), retrieved_at=AS_OF, **sources
    )


def test_a_cost_only_the_letter_names_is_taken_out_of_the_margin():
    book = ReferenceBook()
    ref = book.passage(
        passage("Costs include a $4.0 million charge for the settlement.")
    )
    draft = SpecialCostsDraft.model_validate(
        {
            "costs": [
                {"name": name, "value": value, "scale": "million", "ref": ref}
                for name, value in (
                    ("settlement", 4.0),
                    ("settlement, again in the table", 4.0),
                    ("invented charge", 9.0),
                    ("stock-based compensation", 4.0),
                )
            ]
        }
    )
    assert len(special_cost_problems(draft, book)) == 2
    costs = special_costs(draft, date(2026, 9, 30), book)
    assert [(c.name, c.amount) for c in costs] == [("settlement", 4e6)]

    trends = Trends(history(_company(profit=4)), costs)
    margin = trends.margin("quarter", date(2026, 9, 30))
    assert (margin.profit, margin.one_off) == (1e6, 4e6)
    assert trends.margin("year_to_date", date(2026, 9, 30)).one_off == 4e6
    assert trends.margin("quarter", date(2025, 9, 30)).one_off == 0

    sheet = SheetBuilder(
        trends,
        ReferenceBook(),
        lines=None,
        prior_lines=None,
        annual_lines=None,
        retrieved_at=AS_OF,
    ).build([])
    assert "now and none then; now: settlement. Without them" in sheet.render()


def test_margin_is_shown_with_and_without_special_costs():
    sheet = _builder(_company(profit=20, one_off=2)).build([])
    margin = next(t for _, t in sheet.results if t.startswith("Operating profit in Q3"))

    # 5.0 of 27.5 is 18.2%; with the 2.0 charge added back, 7.0 is 25.5%.
    assert "18.2% of revenue, against 20.0% a year earlier" in margin
    assert "Without them: 25.5% against 20.0%, +5.5 points" in margin


def test_years_on_an_old_basis_are_not_compared_with_new_quarters():
    figures = [
        f.model_copy(update={"old_basis": True}) if f.span == "year" else f
        for f in _company()
    ]
    sheet = _builder(figures).build([])

    assert "do not compare them with recent quarters" in sheet.results[0][1]


def _two_lines():
    q3, q3_before = date(2026, 9, 30), date(2025, 9, 30)
    current = lines(
        line("Network", {q3: 16.5e6, q3_before: 15e6}, nine=(q3_before, 45e6)),
        line("Services", {q3: 12e6, q3_before: 10e6}, nine=(q3_before, 30e6)),
    )
    annual = lines(
        line("Network", {}, year=(date(2025, 12, 31), 60e6)),
        line("Services", {}, year=(date(2025, 12, 31), 40e6)),
        form="10-K",
    )
    return current, annual


def test_watch_levels_are_computed_from_the_year_ago_quarter():
    current, annual = _two_lines()
    builder = _builder(_company(), lines=current, annual_lines=annual)
    report = next_report(builder, date(2027, 1, 28))
    assert report is not None
    menu = {
        c.measure: c.level for c in watch_candidates(builder, LetterFigures(), report)
    }

    assert report.period == "Q4 FY2026"
    assert "10-K" in report.where and "Jan 28, 2027" in report.when
    # 25.0 a year earlier, growing 10% as in the last quarter.
    assert menu["Revenue in Q4 FY2026"].startswith("$27.5 million would keep growth")
    # The year's 60 minus nine months' 45 is 15; at +10% that is 16.5.
    assert (
        "takes $16.5 million in Q4 FY2026, against $15.0 million"
        in (menu["Network revenue growth in Q4 FY2026, year over year"])
    )
    bars = {
        c.measure: [b.text for b in c.bars]
        for c in watch_candidates(builder, LetterFigures(), report)
    }
    assert bars["Revenue in Q4 FY2026"][0].startswith("$27.5 million, which keeps")
    # 15 and 10 a year ago: total +10% is 27.5, Network gives 16.5, Services 11.
    assert (
        "Services must grow about +10.0%"
        in (menu["Services growth in Q4 FY2026, against Network"])
    )


def test_no_level_is_invented_across_a_change_of_basis():
    figures = [
        f.model_copy(update={"old_basis": True}) if f.end < date(2026, 1, 1) else f
        for f in _company()
    ]
    current, annual = _two_lines()
    builder = _builder(figures, lines=current, annual_lines=annual)
    report = next_report(builder, None)
    assert report is not None
    menu = {
        c.measure: c.level for c in watch_candidates(builder, LetterFigures(), report)
    }

    assert "Revenue in Q4 FY2026" not in menu
    assert (
        "Keeping that pace"
        not in menu["Network revenue growth in Q4 FY2026, year over year"]
    )


def test_profit_up_with_cash_down_is_pointed_out():
    now, before = QUARTERS[3, 2026], QUARTERS[3, 2025]
    figures = [
        figure("revenue", "quarter", now, 100),
        figure("operating_income", "year_to_date", now, 60),
        figure("operating_income", "year_to_date", before, 40),
        figure("revenue", "year_to_date", now, 300),
        figure("revenue", "year_to_date", before, 280),
        figure("operating_cash_flow", "year_to_date", now, 30),
        figure("operating_cash_flow", "year_to_date", before, 60),
    ]

    texts = [text for _, text in _builder(figures).build([]).tensions]

    assert any("rose to $60" in t and "fell 50.0%" in t for t in texts)


def test_the_word_for_a_change_in_growth():
    assert pace(0.05, 0.10) == "slower than before"
    assert pace(0.10, 0.05) == "faster than before"
    assert pace(0.110, 0.102) == "about the same pace"
    assert pace(-0.05, 0.12) == "a fall after growth"
    assert pace(-0.30, -0.40) == "a smaller fall"
    assert pace(-0.40, -0.30) == "a deeper fall"


def test_lines_that_sell_to_each_other_are_explained():
    quarters = {QUARTERS[3, 2026]: 20e6, QUARTERS[3, 2025]: 18e6}
    both = lines(line("Chips", quarters), line("Factory", quarters))

    rows = _builder(_company(), lines=both).build([]).lines

    assert any(
        "sell to each other and add up to $40.0 million" in text for _, text in rows
    )


def test_a_forecast_below_the_last_quarter_is_pointed_out():
    figures = [f for f in _company(growth=1.3) if f.span == "quarter"]
    figures.append(figure("gross_profit", "quarter", QUARTERS[3, 2026], 26e6))
    builder = _builder(figures)
    report = next_report(builder, None)
    margin = OutlookItem(
        measure="Gross margin",
        period="Q4 FY2026",
        low=71,
        high=72,
        unit="percent",
        refs=["E1"],
    )
    revenue = margin.model_copy(
        update={"measure": "Revenue", "low": 27e6, "high": 28e6, "unit": "USD"}
    )
    letter = LetterFigures(
        outlook=[
            Outlook(item, kind, 4, 2026, adjusted=False, extra_week=False)
            for item, kind in ((revenue, "revenue"), (margin, "gross_margin"))
        ]
    )

    growth, gross = forecast_conflicts(builder, letter, report)

    assert "+8.0% to +12.0%, slower than the +30.0%" in growth
    assert "71.0% to 72.0% in Q4 FY2026, below the 80.0%" in gross


def test_a_rate_forecast_away_from_the_last_quarter_is_pointed_out():
    builder = _builder(_company())
    report = next_report(builder, None)
    take = OutlookItem(
        measure="Take rate",
        period="Q4 FY2026",
        low=25.6,
        high=25.6,
        unit="percent",
        refs=["E1"],
    )
    letter = LetterFigures(
        measures=[Measure("Take rate", 26.2, "percent", None, None, None, None, ())],
        outlook=[Outlook(take, "other", 4, 2026, adjusted=False, extra_week=False)],
    )

    assert forecast_conflicts(builder, letter, report) == [
        "Management expects Take rate of 25.6% in Q4 FY2026, below the 26.2% of the "
        "last quarter."
    ]
    menu = {c.measure: c for c in watch_candidates(builder, letter, report)}
    assert "It was 26.2% in the last quarter." in menu["Take rate in Q4 FY2026"].level


def test_cash_from_before_a_sale_is_shown_but_not_offered_as_a_bar():
    figures = _company()
    for end in (QUARTERS[3, 2026], QUARTERS[4, 2025]):
        figures.append(figure("operating_cash_flow", "quarter", end, 9e6))
        figures.append(figure("capital_spending", "quarter", end, 1e6))
    figures.append(figure("net_income", "year_to_date", QUARTERS[3, 2026], 30e6))
    figures.append(figure("continuing_income", "year_to_date", QUARTERS[3, 2026], 15e6))
    builder = _builder(figures)
    report = next_report(builder, None)

    cash = next(
        c
        for c in watch_candidates(builder, LetterFigures(), report)
        if c.measure.startswith("Cash left")
    )

    assert "not like for like" in cash.level
    assert [b.text for b in cash.bars] == ["$8.00 million, the level the last quarter"]


def test_peers_are_set_beside_the_company_over_the_same_twelve_months():
    rows = _builder(_company()).build([_peer()]).peers

    assert rows[0][1].startswith("This company, twelve months to 2026-09-30:")
    # 25 + 3 x 27.5 = 107.5 against 23 + 3 x 25 = 98 a year before.
    assert "revenue $107.5 million, +9.7%" in rows[0][1]


def _peer() -> PeerFigures:
    return PeerFigures(
        ticker="PEER",
        name="Peer Inc",
        period_end=date(2026, 9, 30),
        revenue=200e6,
        revenue_growth=0.05,
        profit_margin=0.3,
        evidence=[],
    )


def test_cash_sources_and_uses_are_one_sentence():
    figures = _company()
    end = QUARTERS[3, 2026]
    for metric, value in (
        ("operating_cash_flow", 30e6),
        ("sold_business_investing", 140e6),
        ("buybacks", 80e6),
        ("capital_spending", 5e6),
    ):
        figures.append(figure(metric, "year_to_date", end, value))
    figures.append(figure("cash", "instant", end, 207e6))
    figures.append(figure("cash", "instant", date(2025, 12, 31), 136e6))
    builder = _builder(figures)

    sheet = builder.build([])
    text = next(t for _, t in sheet.cash if t.startswith("Where cash came from"))

    assert "$30.0 million from operations" in text
    assert "$140.0 million from the investing cash of businesses since sold" in text
    assert "$80.0 million on buybacks" in text
    assert "went from $136.0 million at the end of FY2025 to $207.0 million" in text
    assert sheet.anchors["cash"] in {ref for ref, _ in sheet.cash}


def test_a_sold_business_is_left_out_of_both_periods():
    figures = _company()
    figures.append(figure("net_income", "year_to_date", QUARTERS[3, 2026], 30e6))
    figures.append(figure("continuing_income", "year_to_date", QUARTERS[3, 2026], 15e6))

    results = _builder(figures).build([]).results

    assert any("no change between them comes from the sale" in t for _, t in results)


def test_leadership_changes_are_told_in_filing_order():
    def event(text, filed_on, key):
        found = passage(text, key=key)
        evidence = found.evidence.model_copy(
            update={"form": "8-K", "filed_on": filed_on}
        )
        return replace(found, evidence=evidence)

    events = [
        event(
            "Item 5.02. Departure of Directors.\nOn November 22, 2026, the Board "
            "reinstated Ann Lee as Chief Executive Officer.",
            date(2026, 11, 23),
            "b",
        ),
        event(
            "Item 5.02. Departure of Directors; Appointment of Certain Officers;\n"
            "On November 11, 2026, Ann Lee "
            "resigned due to violations of the Code of Conduct. The Board appointed "
            "Bo Kim as interim Chief Executive Officer.",
            date(2026, 11, 12),
            "a",
        ),
    ]

    [(_, text)] = _builder(_company()).leadership(events)

    assert text.index("resigned due to violations") < text.index("reinstated")
    assert "Item 5.02" not in text and "Departure of" not in text
    assert "interim Chief Executive Officer" in text
