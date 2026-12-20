"""The model copies numbers from a letter; code checks and compares them."""

from datetime import date

from app.agents.asset_thesis.economic.letter import (
    LetterDraft,
    letter_facts,
    letter_figures,
    letter_problems,
)
from app.agents.asset_thesis.economic.references import ReferenceBook
from app.agents.asset_thesis.economic.trends import Trends
from tests.economic.helpers import figure, history, passage

Q3, Q3_BEFORE = date(2026, 9, 30), date(2025, 9, 30)


def _measure(ref, value, change, name="Gross dollar volume"):
    return {
        "name": name,
        "value": value,
        "scale": "trillion",
        "unit": "USD",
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
    draft = _draft([_measure(ref, 3.0, 9)])

    assert letter_problems(draft, book) == [
        f"'Gross dollar volume': 9 is not printed in {ref}"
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
