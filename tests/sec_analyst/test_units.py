import pytest

from app.workflows.sec_analyst.units import with_units

THOUSANDS = """(In thousands)
Strip resorts: 2022 = $3,142,308; 2021 = $1,738,211
Regional: 2022 = 1,294,630; 2021 = 1,217,814"""


@pytest.mark.parametrize(
    "text, expected",
    [
        ("The Strip earned $3,142,308.", "The Strip earned $3,142,308 thousand."),
        ("It earned $1,294,630 (in millions).", "It earned $1,294,630 thousand."),
        # Already complete, or not copied from the table.
        ("It earned $3,142 million.", "It earned $3,142 million."),
        ("It earned $3,142,308 thousand.", "It earned $3,142,308 thousand."),
        # A wrong unit: that would be three trillion.
        ("It earned $3,142,308 million.", "It earned $3,142,308 thousand."),
        ("It earned $3,142,308M in 2022.", "It earned $3,142,308 thousand in 2022."),
        ("It has $5,000,000 million.", "It has $5,000,000 million."),
        ("It paid $5,000,000.", "It paid $5,000,000."),
    ],
)
def test_an_amount_copied_from_a_table_gets_the_tables_unit(
    text: str, expected: str
) -> None:
    assert with_units(text, [THOUSANDS]) == expected


@pytest.mark.parametrize(
    "source",
    [
        THOUSANDS.replace("(In thousands)", ""),
        THOUSANDS + "\nThe Strip paid a fine of $3,142,308 in full.",
        THOUSANDS + "\n(in millions)",
    ],
)
def test_an_unclear_unit_is_not_written(source: str) -> None:
    text = "The amount was $3,142,308."
    assert with_units(text, [source]) == text
