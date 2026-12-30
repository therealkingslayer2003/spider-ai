"""What the model writes must be printed in what it cites."""

from app.domain.schemas.economic_thesis import Fact
from app.workflows.asset_thesis.economic.checks import (
    fact_problems,
    reading_problems,
    repaired_fact,
)
from app.workflows.asset_thesis.economic.filing_changes import new_passages
from app.workflows.asset_thesis.economic.references import ReferenceBook
from tests.thesis.economic.helpers import filing, passage


def _book():
    book = ReferenceBook()
    book.figure("Cash from operations: $11.9 billion, -6.2% from a year earlier.", [])
    return book


def test_rounded_numbers_pass_and_invented_ones_do_not():
    book = _book()

    def problems(text):
        return fact_problems("x", Fact(text=text, refs=["F1"]), book)

    assert problems("Cash from operations fell 6% to $12 billion.") == []
    assert "is not stated in F1" in problems("It fell 8%.")[0]
    assert problems("Cash from operations rose 6.2%.") != []
    assert problems("It spent $14 billion.") != []


def test_unknown_refs_and_advice_are_reported():
    book = _book()

    assert fact_problems("x", Fact(text="Cash fell.", refs=["F9"]), book) == [
        "x: F9 does not exist"
    ]
    assert reading_problems("x", "The stock is undervalued.", "") != []


def test_repair_keeps_the_supported_sentence():
    fact = Fact(
        text="Cash fell 6.2% (F1). It will reach $20 billion.", refs=["F1", "F9"]
    )
    fixed = repaired_fact(fact, _book())

    assert fixed == Fact(text="Cash fell 6.2%.", refs=["F1"])
    assert repaired_fact(Fact(text="It was $20 billion.", refs=["F1"]), _book()) is None


def test_only_sentences_absent_from_the_last_report_are_new():
    old = (
        "The company is party to several class actions filed by merchants in "
        "federal courts across the country as of June 30, 2026."
    )
    repeated = old.replace("June 30", "September 30").replace("several", "several")
    ruling = (
        "In September 2026 the appeals court reversed the earlier dismissal and "
        "sent the interchange claims back for trial next year."
    )
    found = new_passages(
        filing(passage(f"{repeated} {ruling}")), filing(passage(old)), max_chars=5000
    )

    assert [p.text for p in found] == [ruling]


def test_a_contract_right_and_a_split_table_amount_are_facts():
    book = ReferenceBook()
    book.passage(passage("Remaining authorization | $ | 5,568 | million"))

    def problems(text):
        return fact_problems("x", Fact(text=text, refs=["E1"]), book)

    assert problems("It has $5,568 left and may elect to pay in shares.") == []
    assert problems("Demand may fall.") != []
