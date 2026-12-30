import pytest

from app.workflows.sec_analyst.checks import (
    clean,
    quarter_problems,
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


# Tesla files results slides as images; the text under them lost every percentage.
SLIDE = (
    "Q3-2025 Q4-2025 Q1-2026 Q2-2026 Q3-2026 YoY "
    "Total revenues 28,095 24,901 22,387 28,236 28,046 Operating margin -322 bp"
)


@pytest.mark.parametrize(
    ("text", "figure"),
    [
        ("The operating margin fell by 322 basis points in FY2025.", "322"),
        ("Revenue was $28,046 million in 2026.", "$28,046 million"),
        ("The margin fell by 322 basis points in the third quarter of 2026.", None),
        ("The margin fell by 322 basis points.", None),
    ],
)
def test_a_quarters_figure_is_not_the_years(text: str, figure: str | None) -> None:
    problems = quarter_problems(text, [SLIDE])
    assert [p.partition(" is printed for a quarter")[0] for p in problems] == (
        [figure] if figure else []
    )
    # Another cited passage states it for the year.
    assert not quarter_problems(text, [SLIDE, f"In 2025 and 2026: {text}"])


@pytest.mark.parametrize(
    ("text", "wrong"),
    [
        ("The operating margin for 2025 was \u2013322 basis points.", True),
        ("The operating margin fell to -322 bp.", True),
        ("The operating margin fell by 322 basis points.", False),
        ("The margin was 322 basis points lower.", False),
        ("The change in operating margin was -322 bp.", False),
        ("The loan costs SOFR plus 88 basis points.", False),
    ],
)
def test_basis_points_are_a_change_not_a_margin(text: str, wrong: bool) -> None:
    assert any("basis points" in p for p in wording_problems(text)) is wrong


@pytest.mark.parametrize(
    ("text", "source", "missing"),
    [
        # A percentage is one number, not also a plain "45".
        ("The share was 45.2%.", "Sales rose 3%", ["45.2%"]),
        # "4M" is part of a name; "$4M" and "87M" are amounts.
        ("4M opened a plant.", "The company opened a plant.", []),
        ("4M spent $4M.", "The company spent $5 million.", ["4M"]),
        ("It has 87M users.", "It has 78 million users.", ["87M"]),
    ],
)
def test_names_and_percentages_are_not_plain_numbers(
    text: str, source: str, missing: list
) -> None:
    assert unsupported_figures(text, [source]) == missing


SHARES = (
    "(in millions)\n"
    "Sales: 2025 Amount = $4,200; 2025 Percent to Sales = 100.0\n"
    "Marketing: 2025 Amount = 1,302; 2025 Percent to Sales = 31.0\n"
    "5.25% Notes due 2031: 2025 Amount = 640"
)
TRENDS = (
    "Paid visits: 2025 = $90.4; 2024 = $80.1; Change 2025 vs. 2024 = 13%\n"
    "Members: 2025 = 61.2; 2024 = 52.8; Change 2025 vs. 2024 = 16\n"
    "Stores: 2025 = 44; 2024 = 47; Change 2025 vs. 2024 = (6)"
)


@pytest.mark.parametrize(
    ("text", "source", "missing"),
    [
        ("Marketing took 31.0% of sales.", SHARES, []),
        ("Members grew 16%, stores fell 6%.", TRENDS, []),
        # Neither a dollar column nor a rate in a row's name makes a percentage.
        ("Marketing took 1302% of sales.", SHARES, ["1302%"]),
        ("The notes are 640% of sales.", SHARES, ["640%"]),
        ("Members were 61.2%.", TRENDS, ["61.2%"]),
        # Without labels nothing says what the column is.
        ("Marketing took 31.0% of sales.", "Marketing | 1,302 | 31.0", ["31%"]),
    ],
)
def test_a_percentage_column_may_leave_the_sign_to_its_heading(
    text: str, source: str, missing: list
) -> None:
    assert unsupported_figures(text, [source]) == missing


@pytest.mark.parametrize(
    ("text", "header", "missing"),
    [
        ("Sales rose in fiscal 2026.", "September 01, 2025 2025-08-02", []),
        ("Sales rose in Q2 FY 2024.", "March 01, 2025 2025-02-01", []),
        ("Sales rose in fiscal 2027.", "September 01, 2025 2025-08-02", ["2027"]),
        # Only a fiscal year has a number of its own.
        ("Sales rose in 2026.", "September 01, 2025 2025-08-02", ["2026"]),
        ("Notes due 2031 in fiscal 2026.", "May 01, 2025 2025-03-31", ["2031"]),
    ],
)
def test_a_fiscal_year_may_differ_from_the_dates_it_covers(
    text: str, header: str, missing: list
) -> None:
    assert unsupported_figures(text, [f"{header}\nSales rose."]) == missing


CASH = (
    "(in millions)\n"
    "Cash and cash equivalents: December 31, 2025 = $7,310; December 31, 2024 = "
    "$6,955; December 31, 2023 = $7,802\n"
    "Net loss: Nine Months 2025 = (820); Q3 2025 = (310); Q3 2024 = (455)"
)


@pytest.mark.parametrize(
    ("text", "supported"),
    [
        ("Cash and cash equivalents rose by $355 million in 2025.", True),
        ("Cash and equivalents increased $355 million from 2024 to 2025.", True),
        ("The net loss narrowed, a change of $145 million.", True),
        # The wrong direction, years, row or length of period.
        ("Cash and cash equivalents fell by $355 million in 2025.", False),
        ("Cash and equivalents rose $355 million from 2023 to 2025.", False),
        ("Receivables rose by $355 million in 2025.", False),
        ("The net loss changed by $510 million.", False),
        # Not said to be a change, or simply wrong.
        ("Cash and cash equivalents were $355 million in 2025.", False),
        ("Cash and cash equivalents rose by $365 million in 2025.", False),
    ],
)
def test_a_change_between_two_periods_of_a_row_is_worked_out(
    text: str, supported: bool
) -> None:
    assert (unsupported_figures(text, [CASH]) == []) is supported


BALANCE = (
    "(In millions)\n"
    "Total liabilities: June 30, 2024 (Unaudited) = 128,218; December 31, 2023 = "
    "137,213\n"
    "Net income: Three Months Ended June 29, 2024 = 21,448; Three Months Ended "
    "July 1, 2023 = 19,881; Nine Months Ended June 29, 2024 = 79,000; Nine Months "
    "Ended July 1, 2023 = 74,039"
)


@pytest.mark.parametrize(
    ("text", "supported"),
    [
        ("Net income grew 7.9% in the quarter ended June 29, 2024.", True),
        ("Net income grew by about 8%.", True),
        ("Total liabilities fell by $8,995 million between the two dates.", True),
        # Another base, direction, or length of period; or no change at all.
        ("Net income grew 7.3% in the quarter ended June 29, 2024.", False),
        ("Net income fell 7.9% in the quarter ended June 29, 2024.", False),
        ("Net income grew 6.7% in the quarter ended June 29, 2024.", False),
        ("Net income was 7.9% in the quarter ended June 29, 2024.", False),
    ],
)
def test_a_percentage_change_of_a_row_is_worked_out(text: str, supported: bool) -> None:
    assert (unsupported_figures(text, [BALANCE]) == []) is supported


def test_a_change_may_rest_on_figures_another_sentence_gives() -> None:
    text = "That is an increase of $1,567 million, or 7.9%."
    before = "It was $19,881 million, then $21,448 million."
    assert unsupported_figures(text, [BALANCE], before) == []
    assert unsupported_figures(text, [BALANCE]) == ["7.9%", "1,567 million"]


@pytest.mark.parametrize(
    ("change", "missing"),
    [
        ("a 62% rise", []),
        ("a rise of $2.3 billion", []),
        ("a 38% rise", ["38%"]),
        ("a fall of 62%", ["62%"]),
    ],
)
def test_a_sentence_with_both_figures_supports_their_change(
    change: str, missing: list
) -> None:
    # Loose text: no row says which figure is the earlier one, but the sentence does.
    source = "Data Center 3.7 6.0 2021 2022"
    verb = "fell" if "fall" in change else "rose"
    text = f"Revenue {verb} from $3.7 billion in 2021 to $6.0 billion in 2022, {change}"
    assert unsupported_figures(text, [source]) == missing


def test_the_difference_of_two_figures_is_not_the_change_of_something_else() -> None:
    source = "Upward adjustments: Nine Months 2026 = 62,853; Nine Months 2025 = 7,312"
    before = "Upward adjustments were $62,853 million, against $7,312 million."
    wrong = "The stake in Anthropic grew by $55,541 million."
    right = "The increase was $55,541 million."
    assert unsupported_figures(wrong, [source], before) == ["55,541 million"]
    assert unsupported_figures(right, [source], before) == []
