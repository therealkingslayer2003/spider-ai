import pytest

from app.agents.sec_analyst.checks import (
    clean,
    readable_amounts,
    says_nothing_is_stated,
    share_price_claimed,
    unsupported_figures,
    wording_problems,
)


@pytest.mark.parametrize(
    ("text", "source"),
    [
        ("GMS of $3.46-3.52 billion, up 5-7%", "$3.46B to $3.52B | +5-7% Y/Y"),
        ("Revenue was $5.6 billion", "(in millions) | Revenue | $ | 5,568"),
        ("87.5 million active buyers", "Active buyers (in thousands) | 87,512"),
        ("It cut about 220 employees, or 12%", "approximately 220 employees (12%)"),
        ("Up to $18.59 billion", "a maximum of $18.59 billion"),
        ("Guarantees reached $118 billion", "maximum exposure was $118.0 billion"),
        ("Over 10 years, from fiscal 2027", "from fiscal 2027"),
        ("The margin fell 7%", "Margin | (7 | )%"),
        ("Due October 25, over 24 months", "next two years"),
        ("The margin for Q4 2026", "Q4 26 Outlook"),
    ],
)
def test_printed_figures_pass(text: str, source: str) -> None:
    assert unsupported_figures(text, [source]) == []


@pytest.mark.parametrize(
    ("text", "source", "missing"),
    [
        ("Revenue was $5.7 billion", "Revenue | $ | 5,568", ["5.7 billion"]),
        ("The margin was 67%", "Revenue of $67 million", ["67%"]),
        ("EBITDA of $183,607 million", "(in thousands) | 183,607", ["183,607 million"]),
        ("It cut 230 employees", "approximately 220 employees", ["230"]),
        ("Shares were sold at $26", "at $27 per share", ["26"]),
        ("The notes mature in 2028", "notes due 2027", ["2028"]),
        ("It owes $32 billion", "up to $32 million", ["32 billion"]),
    ],
)
def test_other_figures_are_reported(text: str, source: str, missing: list) -> None:
    assert unsupported_figures(text, [source]) == missing


def test_labels_leave_the_sentence() -> None:
    assert clean("Sales rose [E1, E2] again (E3).") == "Sales rose again."
    assert clean("Up 5\u20117\u202f% 【E1†L2】.") == "Up 5-7%."


def test_a_gap_is_not_a_fact() -> None:
    assert says_nothing_is_stated("The filings do not provide a figure.")
    assert says_nothing_is_stated(
        "The filings report one total, which includes both, but do not give a split."
    )
    assert not says_nothing_is_stated("The company did not pay a dividend.")


def test_share_price_needs_a_passage_that_mentions_it() -> None:
    claim = "Lower margins could hurt the share price."
    assert share_price_claimed(claim, "Margins fell.")
    assert not share_price_claimed(claim, "Our stock price may decline.")


def test_wording() -> None:
    assert wording_problems("Sales rose.") == []
    assert wording_problems("Sales | 5 | 6")
    assert wording_problems("As E4 says, sales rose.")
    assert wording_problems("The stock price will rise.")
    assert wording_problems("The margin increased to 60% from 62%.")


def test_table_amounts_are_shortened_for_the_reader() -> None:
    text = "It owes $1,298,793 thousand, spent $4,129 million and paid $712 million."
    assert readable_amounts(text) == (
        "It owes $1.30 billion, spent $4.13 billion and paid $712 million."
    )
