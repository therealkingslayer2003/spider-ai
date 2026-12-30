import pytest

from app.workflows.sec_analyst.passage_filter import (
    lists_exhibits,
    says_nothing,
    without_copies,
)
from tests.sec_analyst.test_search import _excerpt


@pytest.mark.parametrize(
    "text",
    [
        "61",
        "93\nTable of Contents",
        "Notes to Consolidated Financial Statements\nAcme Inc. and Subsidiaries",
        "ACME INC.\nCONSOLIDATED STATEMENTS OF CASH FLOWS\n(In millions)\n(Unaudited)",
        "THE ACME COMPANY\n(Exact name of registrant as specified in its charter)",
        "Leases\nThe following table shows lease costs for the years ended June 30:",
        "ACME INC.\nBy: | /s/ Jo Lee\nName: | Jo Lee\nTitle: | General Counsel",
        "Acme Inc. | 2026 Form 10-K | 37",
        "Field: Page; Sequence: 30; Value: 1",
    ],
)
def test_headers_and_titles_say_nothing(text: str) -> None:
    assert says_nothing(text)


@pytest.mark.parametrize(
    "text",
    [
        "Dividends were suspended.",
        "Cash | 1,093 | 874",
        "Data Center $6,043 $3,694",
        "Costs for the three months ended June 30, 2026 were flat compared to 2025.",
        "(8) The shareholder proposal on net-zero emissions policies was defeated:",
        "Our auditor is Lee LLP, and there were no disagreements with it",
    ],
)
def test_statements_and_figures_say_something(text: str) -> None:
    assert not says_nothing(text)


def test_a_list_of_exhibits_is_told_from_a_table() -> None:
    assert lists_exhibits(
        "Exhibit No. | Description\n10.6 | Supply Agreement, dated May 1, 2020\n"
        "10.7* | Bonus Plan (incorporated by reference)\n31(i).1 | Certification"
    )
    assert not lists_exhibits("Rate | 2026 | 2025\nMargin | 10.6 | 9.8\n2.5 | 3 | 4")


def test_the_same_paragraph_with_new_amounts_is_not_a_copy() -> None:
    paragraph = (
        "During the quarter we bought back shares of our common stock for $%s million "
        "under the program our board of directors approved, and we may buy more."
    )
    texts = [paragraph % "410", paragraph % "388", paragraph % "410" + "\n12"]
    found = [
        _excerpt(i, str(i)).model_copy(update={"text": text})
        for i, text in enumerate(texts, 1)
    ]
    assert [item.chunk_id for item in without_copies(found)] == ["1", "2"]
