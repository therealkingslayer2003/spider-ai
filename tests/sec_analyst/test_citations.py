import pytest

from app.workflows.sec_analyst.citations import with_right_sources

PASSAGES = {
    "E1": "Gross margin rose on product mix and tariff refunds.",
    "E2": "Total gross margin percentage: 2026 = 48.8%; 2025 = 46.9%",
    "E3": "Our effective tax rate was 48.8% of pretax income.",
    "E4": "Customer deposits: 2022 = $110,239",
    "E6": "Gross margin percentage: 2024 = 45.0%",
    "E5": "Other liabilities: 2022 = $37,350",
}


@pytest.mark.parametrize(
    ("text", "cited", "expected"),
    [
        # The cause stands in one passage and the figure in another.
        ("Gross margin rose to 48.8% on product mix.", ["E1"], ["E1", "E2"]),
        ("Customer deposits were $110,239 million.", ["E5"], ["E5", "E4"]),
        # Already right, or printed nowhere.
        ("Customer deposits were $110,239 million.", ["E4"], ["E4"]),
        ("Customer deposits were $110,240 million.", ["E5"], ["E5"]),
        # The figure is printed, but for something else.
        ("Card loans were $110,239 million.", ["E5"], ["E5"]),
        ("Sales in Europe rose 46.9%.", ["E1"], ["E1"]),
        # The cited passage gives this margin itself: the model copied it wrongly.
        ("Gross margin percentage was 48.8%.", ["E6"], ["E6"]),
        # No known passage at all.
        ("Customer deposits were $110,239 million.", ["E9"], ["E9"]),
        ("Customer deposits were $110,239 million.", [], []),
    ],
)
def test_the_passage_that_prints_the_figure_is_added(
    text: str, cited: list[str], expected: list[str]
) -> None:
    assert with_right_sources(text, cited, PASSAGES, 3) == expected


def test_no_more_passages_than_a_reader_can_check() -> None:
    text = "Customer deposits were $110,239 million."
    assert with_right_sources(text, ["E5"], PASSAGES, 1) == ["E5"]
