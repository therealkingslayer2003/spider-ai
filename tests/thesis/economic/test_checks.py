"""What the model writes must be printed in what it cites."""

from app.domain.schemas.economic_thesis import Fact
from app.workflows.asset_thesis.economic.checks import (
    clean,
    fact_problems,
    quarter_of,
    reading_problems,
    repaired_fact,
    repaired_reading,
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


def test_a_reading_may_only_use_numbers_of_its_own_facts():
    source = "Cash from operations: $11.9 billion, -6.2% from a year earlier."

    assert reading_problems("x", "Cash fell 6.2%.", source) == []
    found = reading_problems("x", "The share count fell 1.0%.", source)
    assert "not in the facts this item cites" in found[0]


def test_direction_and_size_words_must_agree_with_the_facts():
    faster = "Marketplace revenue: +9.1%, faster than before (+4.8%)."
    assert "say faster" in reading_problems("x", "Growth is slowing.", faster)[0]
    assert reading_problems("x", "Growth sped up.", faster) == []

    unknown = "The company cannot reasonably estimate the possible fines."
    assert (
        "cannot be estimated"
        in reading_problems("x", "Any fine would be small next to profit.", unknown)[0]
    )


def test_an_empty_word_is_no_text():
    assert repaired_reading("null", "") is None
    assert repaired_reading("None.", "") is None


def test_a_number_keeps_the_period_of_the_sentence_that_prints_it():
    source = (
        "Cash from operations, twelve months to 2026-09-30: $598.1 million.\n"
        "Cash from operations in the first 9 months of FY2026: $281.0 million."
    )

    wrong = reading_problems(
        "r", "In the first 9 months of FY2026 it made $598.1 million.", source
    )
    right = reading_problems(
        "r", "In the first 9 months of FY2026 it made $281.0 million.", source
    )

    assert "is for 12 months, not 9 months of FY2026" in wrong[0]
    assert right == []
    quarter = reading_problems(
        "r",
        "Revenue in FY2027 is $126.1 billion.",
        "Revenue, Q4 FY2027: $126.1 billion.",
    )
    assert "is for Q4 FY2027, not FY2027" in quarter[0]


def test_a_date_must_be_given_by_the_sources():
    source = "On November 22, 2026, the board reinstated the chief executive."

    assert reading_problems("r", "He returned on December 8, 2026.", source)
    assert reading_problems("r", "He returned on November 22.", source) == []
    assert reading_problems("t", "Due February 24.", source, dates=False) == []


def test_a_reported_quarter_is_not_told_as_a_forecast():
    latest = quarter_of("Q3 FY2027")
    source = "Revenue in Q3 FY2027: $115.8 billion."

    past = reading_problems(
        "r", "Q3 FY2027 is projected at $115.8 billion.", source, latest
    )
    ahead = reading_problems(
        "r", "Management expects Q4 FY2027 to grow from Q3 FY2027.", source, latest
    )

    assert "already reported" in past[0]
    assert ahead == []


def test_words_that_start_like_a_month_are_not_dates():
    source = "Margin: 21.0%. Cash fell 25.3%."

    for text in ("The margin 21.0% held.", "Cash declined 25.3%."):
        assert not [p for p in reading_problems("r", text, source) if "date" in p]
    assert reading_problems("r", "It closed Sept 30.", source)


def test_a_past_figure_may_be_the_bar_for_a_quarter_ahead():
    latest = quarter_of("Q3 FY2027")
    source = "Operating margin in Q3 FY2027: 66.9%."

    ahead = "Will the margin in Q4 FY2027 stay at 66.9% or higher?"
    assert reading_problems("q", ahead, source, latest) == []
    assert reading_problems("q", "The FY2027 margin was 66.9%.", source, latest)


def test_an_id_lead_in_is_cut_from_the_sentence():
    assert clean("F20 shows that revenue grew 110.1%.") == "Revenue grew 110.1%."
    assert clean("Margin was 66.9%, while F6 shows 66.3% earlier.").endswith(
        "while 66.3% earlier."
    )
