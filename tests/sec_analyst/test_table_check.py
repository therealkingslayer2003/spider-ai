import pytest

from app.workflows.sec_analyst.table_check import table_problems

LOSS = (
    "(in millions)\n"
    "EBIT: Third Quarter 2025 = (1,410); Third Quarter 2026 = (1,058); "
    "First Nine Months 2025 = (3,588); First Nine Months 2026 = (2,754)"
)
MARGINS = (
    "(in millions)\n"
    "Automotive leasing: Q3 2026 = 184; Q3 2025 = 225; Change = (18)%\n"
    "Gross profit total automotive: Q3 2026 = $3,806; Q3 2025 = $3,615\n"
    "Gross margin total automotive: Q3 2026 = 18.5%; Q3 2025 = 17.0%\n"
    "Total gross profit: Q3 2026 = $5,494; Q3 2025 = $5,054\n"
    "Total gross margin: Q3 2026 = 19.6%; Q3 2025 = 18.0%"
)


@pytest.mark.parametrize(
    ("fact", "source", "reason"),
    [
        ("The loss was $1.41 billion in the third quarter of 2026.", LOSS, "not 2026"),
        ("The loss was $2.75 billion in Q3 2026.", LOSS, "not for a quarter"),
        (
            "Automotive gross margin rose from 18.0% to 18.5%.",
            MARGINS,
            '18.0% is in the row "Total gross margin" but 18.5%',
        ),
        (
            "Automotive gross margin rose to 18.5% from 18.0% a year earlier.",
            MARGINS,
            'but 18.0% is in the row "Total gross margin"',
        ),
        (
            "Automotive gross profit was $5.49 billion in Q3 2026.",
            MARGINS,
            'not "Gross profit total automotive"',
        ),
        # One row, but a quarter against nine months.
        (
            "The loss rose from $1.06 billion to $2.75 billion.",
            LOSS,
            'is for "Third Quarter 2026" but 2.75 billion is for "First Nine Months',
        ),
        # "(18)%" is another number than 18.0%.
        (
            "Margin was 18.0% in 2026.",
            MARGINS.rsplit("\n", 1)[0],
            "18.0% is not printed",
        ),
    ],
)
def test_a_figure_from_another_row_or_period_is_a_problem(
    fact: str, source: str, reason: str
) -> None:
    (problem,) = table_problems(fact, [source])
    assert reason in problem


@pytest.mark.parametrize(
    ("fact", "source"),
    [
        ("The loss was $1.06 billion in the third quarter of 2026.", LOSS),
        ("It lost $1.06 billion in Q3 2026, against $1.41 billion a year ago.", LOSS),
        ("The loss fell to $2.75 billion from $3.59 billion.", LOSS),
        ("Automotive gross margin rose from 17.0% to 18.5%.", MARGINS),
        # Two measures side by side may come from two rows.
        ("Automotive margin was 18.5% and total gross margin 19.6%.", MARGINS),
        # A fiscal year may differ from the year in the heading.
        ("It lost $1.06 billion in the third quarter of fiscal 2027.", LOSS),
        # A sentence in the passage supports it, whatever the table says.
        (
            "The loss was $1.41 billion in 2026.",
            LOSS + "\nThe 2026 loss was $1.41 billion.",
        ),
        # Nothing is known about a table without labels.
        ("The loss was $1.41 billion in 2026.", "(in millions)\nEBIT | 1,410 | 1,058"),
        ("It cut 220 jobs.", "It cut 220 jobs."),
    ],
)
def test_facts_that_fit_the_table_or_cannot_be_checked_pass(
    fact: str, source: str
) -> None:
    assert table_problems(fact, [source]) == []


def test_the_same_row_in_two_filings_counts_as_one() -> None:
    sources = [
        "Gross margin: 2025 = 17.0%",
        "Gross margin: Nine Months 2026 = 18.7%",
    ]
    fact = "Gross margin rose from 17.0% in 2025 to 18.7% in 2026."
    assert table_problems(fact, sources) == []


def test_the_right_row_may_be_in_a_passage_the_fact_did_not_cite() -> None:
    totals = (
        "Gross margin total automotive & services: Q3 2026 = 18.0%\n"
        "Total gross margin: Q3 2026 = 19.6%"
    )
    cars = "Gross margin total automotive: Q3 2026 = 18.5%"
    for wrong in ("19.6%", "18.0%"):
        fact = f"Automotive gross margin was {wrong} in Q3 2026."
        (problem,) = table_problems(fact, [totals], [totals, cars])
        assert problem.endswith('not "Gross margin total automotive"')
    # A fact that names the wider group means the wider row.
    fact = "Gross margin of automotive and services was 18.0% in Q3 2026."
    assert table_problems(fact, [totals], [totals, cars]) == []
    # Another period's row is no better.
    older = "Gross margin total automotive: Q3 2025 = 17.0%"
    fact = "Automotive gross margin was 18.0% in Q3 2026."
    assert table_problems(fact, [totals], [totals, older]) == []


def test_a_longer_name_for_the_same_figure_is_no_better_row() -> None:
    release = "(in millions)\nOperating activities: Year Ended 2025 = $3,140"
    annual = (
        "(in millions)\n"
        "Net cash provided by operating activities: Year Ended 2025 = $3,140"
    )
    fact = "Cash provided by operating activities was $3.14 billion in 2025."
    assert table_problems(fact, [release], [release, annual]) == []


def test_a_percentage_column_without_signs_is_checked_like_any_other() -> None:
    table = "Gross profit: 2025 Percent to Sales = 61.4; 2024 Percent to Sales = 60.2"
    assert table_problems("Gross profit was 61.4% of sales in 2025.", [table]) == []
    (problem,) = table_problems("Gross profit was 60.2% of sales in 2025.", [table])
    assert "not 2025" in problem
