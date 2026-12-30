"""The model copies numbers from a letter; code checks and compares them."""

from datetime import date

from app.workflows.asset_thesis.economic.filings import _event_body, _letter_end
from app.workflows.asset_thesis.economic.letter import (
    LetterDraft,
    MeasuresDraft,
    anchored,
    letter_facts,
    letter_figures,
    letter_problems,
    measured,
    merged,
)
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
