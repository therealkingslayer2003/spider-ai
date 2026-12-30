from unittest.mock import AsyncMock

import pytest

from app.workflows.sec_analyst.figure_reader import (
    FigureReader,
    FigureReading,
    has_figures,
)

PASSAGE = "Receivables were $1.9 billion. Customer I represented 27% of them."


def _reader(difference: str) -> tuple[FigureReader, AsyncMock]:
    llm = AsyncMock()
    llm.generate.return_value = FigureReading(
        quote="Receivables were $1.9 billion.",
        figure_is="all receivables of the company",
        difference=difference,  # type: ignore[arg-type]
    )
    return FigureReader(llm), llm


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("One customer owes $1.9 billion.", True),
        ("Sales rose 5%.", True),
        ("It cut 220 jobs.", True),
        ("Beauty sales decreased low single digits.", True),
        ("Prices rose by a mid-teens percentage.", True),
        ("The notes mature on October 5, 2033.", False),
        ("Growth was held back by weak demand.", False),
    ],
)
def test_only_facts_with_an_amount_are_read(text: str, expected: bool) -> None:
    assert has_figures(text) is expected


async def test_a_misread_figure_is_reported_with_what_it_is() -> None:
    reader, llm = _reader("other_subject")
    problem = await reader.problem("One customer owes $1.9 billion.", [PASSAGE])
    assert problem and "all receivables of the company" in problem
    prompt = llm.generate.await_args.args[0]
    assert PASSAGE in prompt
    assert "One customer owes $1.9 billion." in prompt


async def test_a_right_figure_is_no_problem() -> None:
    reader, _ = _reader("none")
    assert await reader.problem("Receivables were $1.9 billion.", [PASSAGE]) is None


async def test_no_figures_cost_no_call() -> None:
    reader, llm = _reader("other_subject")
    assert await reader.problem("Demand was weak.", [PASSAGE]) is None
    llm.generate.assert_not_awaited()


async def test_a_failed_reading_does_not_block_the_answer() -> None:
    llm = AsyncMock()
    llm.generate.side_effect = RuntimeError("model gone")
    assert await FigureReader(llm).problem("Sales rose 5%.", [PASSAGE]) is None
