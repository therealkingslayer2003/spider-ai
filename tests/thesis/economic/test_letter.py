"""The model copies numbers from a letter; code checks and compares them."""

from datetime import date

from app.workflows.asset_thesis.economic.filings import _event_body, _letter_end
from app.workflows.asset_thesis.economic.letter import (
    LetterDraft,
    MeasuresDraft,
    OutlooksDraft,
    anchored,
    letter_facts,
    letter_figures,
    letter_problems,
    measured,
    merged,
)
from app.workflows.asset_thesis.economic.printed import printed_amount
from app.workflows.asset_thesis.economic.references import ReferenceBook
from app.workflows.asset_thesis.economic.trends import Trends
from tests.thesis.economic.helpers import figure, history, passage

Q3, Q3_BEFORE = date(2026, 9, 30), date(2025, 9, 30)


def _measure(ref, value, change, name="Gross dollar volume"):
    return {
        "name": name,
        "value": value,
        "scale": "trillion",
        "unit": "USD",
        "counted": None,
        "change_percent": change,
        "compared_with": "year_ago",
        "ref": ref,
    }


def _outlook(ref, quarter, low, high, spread=None):
    return {
        "measure": "Revenue",
        "kind": "revenue",
        "adjusted": False,
        "quarter": quarter,
        "fiscal_year": 2026,
        "value": low,
        "range_end": high,
        "plus_minus": spread,
        "plus_minus_unit": "percent" if spread else None,
        "scale": "million",
        "unit": "USD",
        "ref": ref,
    }


def _draft(measures=(), outlook=()):
    return LetterDraft.model_validate({"measures": measures, "outlook": outlook})


def _trends():
    return Trends(
        history(
            [
                figure("revenue", "quarter", Q3, 110e6),
                figure("revenue", "quarter", Q3_BEFORE, 100e6),
            ]
        )
    )


def test_trend_and_forecast_check_come_from_two_letters():
    book = ReferenceBook()
    now = book.passage(passage("Volume was $3.0 trillion, up 7%.", key="now"))
    old = book.passage(
        passage("Volume rose 8% to $2.9 trillion. We expect $100 million.", key="old")
    )
    figures = letter_figures(
        _draft([_measure(now, 3.0, 7)]),
        _draft([_measure(old, 2.9, 8)], [_outlook(old, 3, 100, 100)]),
        book,
        _trends(),
    )
    measures, outlook = letter_facts(figures, book)

    assert measures[0][1] == (
        "Gross dollar volume: $3.00 trillion, +7%, after +8% the quarter before."
    )
    assert figures.checks[0].result == "above"
    assert "expected $100.0 million; it was $110.0 million" in outlook[0][1]


def test_a_number_the_letter_does_not_print_is_dropped():
    book = ReferenceBook()
    ref = book.passage(passage("Volume was $3.0 trillion, up 7%."))
    draft = _draft([_measure(ref, 3.5, 7)])

    assert letter_problems(draft, book) == [
        f"'Gross dollar volume': 3.5 is not printed in {ref}"
    ]
    assert letter_figures(draft, None, book, _trends()).measures == []


def test_code_applies_plus_or_minus_and_notes_an_extra_week():
    book = ReferenceBook()
    ref = book.passage(
        passage(
            "Revenue is expected to be $200 million, plus or minus 3%. "
            "The quarter includes an additional week."
        )
    )
    item = letter_figures(
        _draft(outlook=[_outlook(ref, 4, 200, 200, 3)]), None, book, _trends()
    ).outlook[0]

    assert (item.item.low, item.item.high) == (194e6, 206e6)
    assert item.extra_week


def test_the_letter_ends_at_its_legal_part_but_not_before_the_outlook():
    body = [passage(f"Business text {n}.") for n in range(6)]
    note = passage("1 See “Non-GAAP Financial Measures” below.")
    table = passage("Q4 26 Outlook | FY 26 Outlook\nGMS | $3.46B to $3.52B | ~7%")
    legal = passage("Forward-Looking Statements. Actual results may differ.")

    assert _letter_end([*body, note, table, legal, legal]) == 8


def test_a_forecast_filed_under_the_wrong_kind_is_not_checked_against_revenue():
    book = ReferenceBook()
    ref = book.passage(passage("GMS Outlook: $500 million."))
    row = _outlook(ref, 3, 500, 500) | {"measure": "GMS"}

    figures = letter_figures(_draft(), _draft(outlook=[row]), book, _trends())

    assert figures.checks == []


def test_a_table_in_thousands_and_a_separate_change_are_read_correctly():
    book = ReferenceBook()
    ref = book.passage(passage("(in thousands)\nGMS | $2,646,893 | $2,433,000"))
    row = _measure(ref, 2.647, 8.8, "GMS") | {"scale": "billion"}

    measure = letter_figures(_draft([row]), None, book, _trends()).measures[0]

    assert measure.value == 2.647e9
    assert measure.change is None


def test_a_count_says_what_it_counts():
    assert measured(2_043_000, "count", "barrels a day") == "2.04 million barrels a day"
    assert measured(62.72, "USD") == "$62.72"


def test_a_row_moves_to_the_passage_that_prints_its_number():
    book = ReferenceBook()
    wrong = book.passage(passage("Volume was strong.", key="a"))
    right = book.passage(passage("Gross dollar volume | $3.0 | 7%", key="b"))

    draft = MeasuresDraft.model_validate({"measures": [_measure(wrong, 3.0, 7)]})
    draft = anchored(draft, [wrong, right], book)

    assert draft.measures[0].ref == right


def test_a_good_row_survives_a_retry_that_forgets_it():
    book = ReferenceBook()
    ref = book.passage(passage("Volume was $3.0 trillion, up 7%. Buyers +1%."))
    first = MeasuresDraft.model_validate({"measures": [_measure(ref, 3.0, 7)]})
    retry = MeasuresDraft.model_validate(
        {"measures": [_measure(ref, None, 1, "Buyers")]}
    )

    assert [m.name for m in merged([first, retry], book)] == [
        "Buyers",
        "Gross dollar volume",
    ]


def test_an_announcement_is_read_without_its_cover_and_later_items():
    cover = passage("FORM 8-K. Date of report: November 11, 2026.")
    news = passage("Item 5.02 Departure of Certain Officers. The chief resigned.")
    more = passage("The board appointed an interim chief.")
    other = passage("Item 9.01 Financial Statements and Exhibits.")

    assert _event_body([cover, news, more, other]) == [news, more]
    assert _event_body([cover, other]) == []


def test_a_rate_never_carries_a_scale():
    book = ReferenceBook()
    ref = book.passage(passage("Take rate was 26.2%, up 50 bps year-over-year."))
    row = _measure(ref, 26.2, 50, name="Take rate") | {
        "scale": "billion",
        "unit": "percent",
    }

    measures, _ = letter_facts(
        letter_figures(_draft([row]), None, book, _trends()), book
    )

    assert measures[0][1].startswith("Take rate: 26.2%.")
    assert "not a commission rate" in measures[0][1]


def test_two_columns_of_a_table_are_not_one_range():
    book = ReferenceBook()
    ref = book.passage(
        passage("Q4 26 Outlook | FY 26 Outlook Take Rate | ~25.6% | ~25.8%")
    )
    row = _outlook(ref, None, 25.6, 25.8) | {
        "measure": "Take rate",
        "kind": "other",
        "scale": "none",
        "unit": "percent",
    }

    assert "two columns" in letter_problems(_draft(outlook=[row]), book)[0]


def test_a_forecast_takes_the_period_of_its_column():
    book = ReferenceBook()
    ref = book.passage(
        passage(
            "Q4 26 Outlook | FY 26 Outlook\nGMS | $3.46B to $3.52B | ~7%\n"
            "Take Rate | ~25.6% | ~25.8%\nMargin | ~30% | ~30%"
        )
    )
    other = {"kind": "other", "scale": "none", "unit": "percent"}
    rows = [
        _outlook(ref, None, 25.6, None) | other | {"measure": "take_rate"},
        _outlook(ref, 4, 25.8, None) | other | {"measure": "take_rate"},
        # Printed in both columns, so the copied period stands.
        _outlook(ref, 4, 30.0, None) | other | {"measure": "margin"},
    ]
    fixed = anchored(OutlooksDraft.model_validate({"outlook": rows}), [ref], book)
    assert [r.quarter for r in fixed.outlook] == [4, None, 4]
    assert {r.fiscal_year for r in fixed.outlook} == {2026}


def test_an_adjusted_forecast_equal_to_the_reported_one_is_shown_once():
    book = ReferenceBook()
    ref = book.passage(passage("Gross margin is expected to be 71.0% to 72.0%."))
    row = _outlook(ref, 4, 71.0, 72.0) | {
        "measure": "Gross margin",
        "kind": "gross_margin",
        "scale": "none",
        "unit": "percent",
    }
    adjusted = row | {"adjusted": True}

    outlook = letter_figures(
        _draft(outlook=[row, adjusted]), None, book, _trends()
    ).outlook

    assert [o.adjusted for o in outlook] == [False]


def test_a_quarter_forecast_given_as_the_year_is_retried():
    book = ReferenceBook()
    ref = book.passage(
        passage("For the fourth quarter, revenue is expected to be $65.0 million.")
    )
    row = _outlook(ref, None, 65.0, None) | {"measure": "Revenue", "kind": "revenue"}

    assert "forecasts a quarter" in letter_problems(_draft(outlook=[row]), book)[0]


def test_the_sentence_that_prints_a_forecast_decides_its_period():
    book = ReferenceBook()
    ref = book.passage(
        passage(
            "We expect our fourth quarter 2026 tax rate to be lower. We expect 2026 "
            "capital expenditures of $135 million to $145 million. We expect fourth "
            "quarter 2026 revenue of $73 million to $76 million."
        )
    )
    year = _draft(outlook=[_outlook(ref, None, 135, 145)])
    quarter = _draft(outlook=[_outlook(ref, None, 73, 76)])
    assert letter_problems(year, book) == []
    assert "give its quarter" in letter_problems(quarter, book)[0]


def test_a_range_copied_in_another_scale_is_still_printed():
    book = ReferenceBook()
    ref = book.passage(passage("We expect Q4 revenue of $61-64 billion."))
    assert printed_amount(61000, "million", ref, book)
    assert not printed_amount(62000, "million", ref, book)
    assert not printed_amount(61000, "billion", ref, book)
