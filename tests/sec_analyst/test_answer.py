from unittest.mock import AsyncMock

import pytest

from app.agents.asset_thesis.generation import GenerationPolicy
from app.agents.asset_thesis.rag.context_builder import SecFilingContextBuilder
from app.agents.sec_analyst.answer import NOT_FOUND, SecAnswerWriter
from app.domain.schemas.sec_analyst import (
    DraftAnswer,
    DraftFact,
    SecAnswer,
)
from app.domain.schemas.thesis_rag import FilingEvidenceBundle
from app.llm.prompts.thesis_filing_prompt_builder import ThesisFilingPromptBuilder
from app.llm.tokenization import EstimatedChatTokenCounter
from tests.sec_analyst.test_search import _excerpt, _request

JOBS = "We cut approximately 220 employees, or 12% of the workforce."


def _draft(*facts: tuple[str, list[str]], **changes) -> DraftAnswer:
    fields = {"reading": "", "coverage": "stated", "missing": "", **changes}
    return DraftAnswer(facts=[DraftFact(text=t, refs=r) for t, r in facts], **fields)


async def _write(
    *drafts: DraftAnswer,
    texts: tuple[str, ...] = (JOBS, "Sales rose 5%."),
) -> tuple[SecAnswer, AsyncMock]:
    llm = AsyncMock()
    llm.generate.side_effect = drafts
    writer = SecAnswerWriter(
        llm,
        SecFilingContextBuilder(
            EstimatedChatTokenCounter("test"),
            ThesisFilingPromptBuilder(),
            context_window_tokens=8000,
            reserved_output_tokens=1000,
            safety_margin_tokens=100,
        ),
        policy=GenerationPolicy(infra_retries=0, infra_backoff_seconds=0),
    )
    bundle = FilingEvidenceBundle(
        request=_request(),
        parser_version="p",
        splitter_version="s",
        embedding_version="e",
        ranking_version="r",
        excerpts=[
            _excerpt(i, f"c{i}").model_copy(update={"text": text})
            for i, text in enumerate(texts, 1)
        ],
    )
    return await writer.write(bundle), llm


@pytest.mark.asyncio
async def test_facts_keep_their_passages_numbered_by_first_use() -> None:
    answer, llm = await _write(
        _draft(("Sales rose 5% [E2].", ["E2"]), ("It cut 220 jobs.", ["E1", "E2"]))
    )
    assert answer.status == "answered"
    assert [(f.text, f.sources) for f in answer.facts] == [
        ("Sales rose 5%.", [1]),
        ("It cut 220 jobs.", [2, 1]),
    ]
    assert [s.excerpt for s in answer.sources] == ["Sales rose 5%.", JOBS]
    llm.generate.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_wrong_figure_is_retried_with_the_reason() -> None:
    answer, llm = await _write(
        _draft(("It cut 230 jobs.", ["E1"])), _draft(("It cut 220 jobs.", ["E1"]))
    )
    assert answer.facts[0].text == "It cut 220 jobs."
    assert "230 is not printed" in llm.generate.await_args_list[1].args[0]


@pytest.mark.asyncio
async def test_what_still_fails_is_removed_and_the_answer_says_so() -> None:
    wrong = _draft(("It cut 230 jobs.", ["E1"]), ("Sales rose 5%.", ["E2"]))
    answer, _ = await _write(wrong, wrong)
    assert [f.text for f in answer.facts] == ["Sales rose 5%."]
    assert answer.status == "partial_evidence"
    assert answer.missing


@pytest.mark.asyncio
async def test_nothing_confirmed_is_not_an_answer() -> None:
    wrong = _draft(("It cut 230 jobs.", ["E9"]), reading="This could hurt.")
    answer, _ = await _write(wrong, wrong)
    assert answer.status == "insufficient_evidence"
    assert (answer.facts, answer.reading, answer.sources) == ([], None, [])


@pytest.mark.asyncio
async def test_declining_keeps_the_reason_and_related_facts() -> None:
    answer, llm = await _write(
        _draft(
            ("It cut 220 jobs in total.", ["E1"]),
            coverage="not_stated",
            missing="Jobs cut by country.",
        )
    )
    assert answer.status == "insufficient_evidence"
    assert answer.missing == "Jobs cut by country."
    assert len(answer.facts) == 1
    llm.generate.assert_awaited_once()


@pytest.mark.asyncio
async def test_no_passage_that_fits_needs_no_model() -> None:
    answer, llm = await _write(texts=("word " * 9000,))
    assert (answer.status, answer.missing) == ("insufficient_evidence", NOT_FOUND)
    llm.generate.assert_not_awaited()
