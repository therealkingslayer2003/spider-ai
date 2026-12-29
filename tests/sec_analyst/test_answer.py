from unittest.mock import AsyncMock

import pytest

from app.agents.asset_thesis.generation import GenerationPolicy
from app.agents.asset_thesis.rag.context_builder import SecFilingContextBuilder
from app.agents.sec_analyst.answer import (
    JUDGEMENT,
    NO_PRICE_FORECAST,
    NOT_FOUND,
    ONE_CANDIDATE,
    SecAnswerWriter,
)
from app.domain.schemas.sec_analyst import (
    DraftAnswer,
    DraftCandidate,
    DraftFact,
    DraftJudgement,
    SecAnswer,
)
from app.domain.schemas.thesis_rag import FilingEvidenceBundle, FilingEvidenceExcerpt
from app.llm.prompts.thesis_filing_prompt_builder import ThesisFilingPromptBuilder
from app.llm.tokenization import EstimatedChatTokenCounter
from tests.sec_analyst.test_search import _excerpt, _request

JOBS = "We cut approximately 220 employees, or 12% of the workforce."


def _draft(*facts: tuple[str, list[str]], **changes) -> DraftAnswer:
    fields = {
        "reading": "",
        "coverage": "stated",
        "missing": "",
        **changes,
    }
    return DraftAnswer(facts=[DraftFact(text=t, refs=r) for t, r in facts], **fields)


def _writer(llm: AsyncMock) -> SecAnswerWriter:
    return SecAnswerWriter(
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


def _bundle(*excerpts: FilingEvidenceExcerpt) -> FilingEvidenceBundle:
    return FilingEvidenceBundle(
        request=_request(),
        parser_version="p",
        splitter_version="s",
        embedding_version="e",
        ranking_version="r",
        excerpts=list(excerpts),
    )


async def _write(
    *drafts: DraftAnswer,
    texts: tuple[str, ...] = (JOBS, "Sales rose 5%."),
) -> tuple[SecAnswer, AsyncMock]:
    llm = AsyncMock()
    llm.generate.side_effect = drafts
    bundle = _bundle(
        *(
            _excerpt(i, f"c{i}").model_copy(update={"text": text})
            for i, text in enumerate(texts, 1)
        )
    )
    return await _writer(llm).write(bundle), llm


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


@pytest.mark.asyncio
async def test_a_share_price_forecast_is_declined_without_the_model() -> None:
    llm = AsyncMock()
    bundle = _bundle(_excerpt(1, "c1"))
    request = bundle.request.model_copy(update={"share_price_forecast": True})
    answer = await _writer(llm).write(bundle.model_copy(update={"request": request}))
    assert answer.status == "insufficient_evidence"
    assert answer.missing == NO_PRICE_FORECAST
    assert (answer.facts, answer.reading, answer.judgement) == ([], None, None)
    llm.generate.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_model_reads_labelled_tables_and_the_user_the_filing_text() -> None:
    printed = "(In millions) | 2025 | 2026\nLoss | 1,410 | 1,058"
    labelled = "(In millions) | 2025 | 2026\nLoss: 2025 = 1,410; 2026 = 1,058"
    llm = AsyncMock()
    llm.generate.side_effect = [_draft(("The 2026 loss was $1.06 billion.", ["E1"]))]
    answer = await _writer(llm).write(
        _bundle(
            _excerpt(1, "c1").model_copy(
                update={"text": printed, "labelled_text": labelled}
            )
        )
    )
    prompt = llm.generate.await_args.args[0]
    assert "2026 = 1,058" in prompt and "| 1,058" not in prompt
    assert [f.text for f in answer.facts] == ["The 2026 loss was $1.06 billion."]
    assert answer.sources[0].excerpt == printed


@pytest.mark.asyncio
async def test_last_years_figure_is_sent_back_with_its_real_period() -> None:
    llm = AsyncMock()
    llm.generate.side_effect = [
        _draft(("The 2026 loss was $1.41 billion.", ["E1"])),
        _draft(("The 2026 loss was $1.06 billion.", ["E1"])),
    ]
    answer = await _writer(llm).write(
        _bundle(
            _excerpt(1, "c1").model_copy(
                update={
                    "text": "(In millions) | 2025 | 2026\nLoss | 1,410 | 1,058",
                    "labelled_text": "(In millions)\nLoss: 2025 = 1,410; 2026 = 1,058",
                }
            )
        )
    )
    assert 'printed under "2025", not 2026' in llm.generate.await_args_list[1].args[0]
    assert [f.text for f in answer.facts] == ["The 2026 loss was $1.06 billion."]


@pytest.mark.asyncio
async def test_a_right_figure_with_the_wrong_source_is_told_its_passage() -> None:
    answer, llm = await _write(
        _draft(("It cut 220 jobs.", ["E2"])), _draft(("It cut 220 jobs.", ["E1"]))
    )
    assert (
        "220 is not printed in the cited passages but in E1"
        in llm.generate.await_args_list[1].args[0]
    )
    assert [f.text for f in answer.facts] == ["It cut 220 jobs."]
    assert answer.sources[0].excerpt == JOBS


@pytest.mark.asyncio
async def test_a_wrong_source_is_corrected_without_asking_again() -> None:
    answer, llm = await _write(
        _draft(("It cut 220 employees from its workforce.", ["E2"]))
    )
    assert answer.status == "answered"
    assert [source.excerpt for source in answer.sources] == ["Sales rose 5%.", JOBS]
    assert answer.notes == ["fact 1: cited E1"]
    llm.generate.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_growth_rate_the_model_worked_out_is_kept() -> None:
    row = "(In millions)\nNet income: 2024 = 21,448; 2023 = 19,881"
    answer, llm = await _write(
        _draft(
            ("Net income rose from $19,881 million to $21,448 million.", ["E1"]),
            ("That is growth of 7.9%.", ["E1"]),
        ),
        texts=(row,),
    )
    assert answer.status == "answered"
    assert answer.facts[1].text == "That is growth of 7.9%."
    llm.generate.assert_awaited_once()


@pytest.mark.asyncio
async def test_the_reading_may_not_keep_a_figure_whose_fact_was_removed() -> None:
    slide = "Q3-2025 Q3-2026 YoY Operating margin -322 bp"
    wrong = _draft(
        ("The margin fell by 322 basis points in 2025.", ["E1"]),
        ("Sales rose 5%.", ["E2"]),
        reading="The 322 basis point drop could weigh on profit.",
    )
    answer, llm = await _write(wrong, wrong, texts=(slide, "Sales rose 5%."))

    assert "322 is printed for a quarter" in llm.generate.await_args_list[1].args[0]
    assert [f.text for f in answer.facts] == ["Sales rose 5%."]
    assert answer.reading is None


@pytest.mark.asyncio
async def test_the_draft_that_keeps_more_of_the_answer_is_used() -> None:
    # Two problems, two facts left; then one problem and nothing left.
    first = _draft(
        ("It cut 220 jobs.", ["E1"]),
        ("Sales rose 5%.", ["E2"]),
        ("Sales rose 6%.", ["E2"]),
        ("Sales rose 7%.", ["E2"]),
    )
    second = _draft(("It cut 230 jobs.", ["E1"]))
    for drafts in ((first, second), (second, first)):
        answer, _ = await _write(*drafts)
        assert answer.status == "answered"
        assert [f.text for f in answer.facts] == ["It cut 220 jobs.", "Sales rose 5%."]


@pytest.mark.asyncio
async def test_a_direct_answer_beats_more_facts_that_lost_it() -> None:
    lost = _draft(
        ("It cut 230 jobs.", ["E1"]),
        ("Sales rose 5%.", ["E2"]),
        ("The cut was 12%.", ["E1"]),
    )
    direct = _draft(("It cut 220 jobs.", ["E1"]), ("Sales rose 6%.", ["E2"]))
    answer, _ = await _write(lost, direct)
    assert [f.text for f in answer.facts] == ["It cut 220 jobs."]


@pytest.mark.asyncio
async def test_a_retry_without_problems_may_decline() -> None:
    lost = _draft(("It cut 230 jobs.", ["E1"]), ("Sales rose 5%.", ["E2"]))
    declined = _draft(coverage="not_stated", missing="Jobs cut by country.")
    answer, _ = await _write(lost, declined)
    assert answer.status == "insufficient_evidence"
    assert answer.missing == "Jobs cut by country."


async def test_a_copied_table_amount_is_shown_with_its_unit() -> None:
    table = "(In thousands)\nStrip resorts: 2022 = $3,142,308; 2021 = $1,738,211"
    answer, llm = await _write(
        _draft(("The Strip resorts earned $3,142,308 in 2022.", ["E1"])),
        texts=(table,),
    )
    assert answer.facts[0].text == "The Strip resorts earned $3.14 billion in 2022."
    assert llm.generate.await_count == 1


async def test_a_long_list_of_facts_is_sent_back_and_a_slightly_long_one_is_cut() -> (
    None
):
    fact = ("Sales rose 5%.", ["E2"])
    best = _draft(("220 employees were laid off.", ["E1"]))
    answer, llm = await _write(_draft(*[fact] * 9), best)
    assert [f.text for f in answer.facts] == ["220 employees were laid off."]
    assert "9 facts are a list" in llm.generate.await_args_list[1].args[0]

    answer, llm = await _write(_draft(*[fact] * 6))
    assert (len(answer.facts), llm.generate.await_count) == (5, 1)


def _candidates(*facts: tuple[str, str, str]) -> DraftJudgement:
    return DraftJudgement(
        facts=[DraftCandidate(name=n, text=t, refs=[r]) for n, t, r in facts],
        reading="",
        coverage="stated",
        missing="",
    )


async def _judged(*drafts: DraftJudgement) -> tuple[SecAnswer, AsyncMock]:
    llm = AsyncMock()
    llm.generate.side_effect = drafts
    bundle = _bundle(
        _excerpt(1, "c1").model_copy(update={"text": JOBS}),
        _excerpt(2, "c2").model_copy(update={"text": "Sales rose 5%."}),
    )
    request = bundle.request.model_copy(update={"judgement": True})
    return await _writer(llm).write(bundle.model_copy(update={"request": request})), llm


BOTH = _candidates(
    ("Job cuts", "It cut 220 jobs.", "E1"), ("Sales growth", "Sales rose 5%.", "E2")
)


@pytest.mark.asyncio
async def test_an_opinion_question_gets_named_candidates() -> None:
    answer, llm = await _judged(BOTH)
    assert answer.judgement == JUDGEMENT
    assert [f.candidate for f in answer.facts] == ["Job cuts", "Sales growth"]
    assert answer.status == "answered"
    assert llm.generate.await_args.kwargs["response_schema"] is DraftJudgement
    assert "asks for an opinion" in llm.generate.await_args.args[0]


@pytest.mark.parametrize(
    ("coverage", "status", "said"),
    [
        ("partly_stated", "answered", JUDGEMENT),
        ("not_stated", "insufficient_evidence", None),
    ],
)
@pytest.mark.asyncio
async def test_two_candidates_answer_an_opinion_question(
    coverage: str, status: str, said: str | None
) -> None:
    draft = BOTH.model_copy(update={"coverage": coverage, "missing": "No ranking."})
    answer, _ = await _judged(draft, draft)
    assert (answer.status, answer.judgement) == (status, said)
    assert (answer.missing is None) == (status == "answered")


@pytest.mark.asyncio
async def test_a_candidate_repeated_after_the_retry_is_shown_once() -> None:
    draft = _candidates(
        ("Job cuts", "It cut 220 jobs.", "E1"),
        (
            "Job cuts that shrink the whole workforce",
            "It cut 12% of the workforce.",
            "E1",
        ),
        ("Sales growth", "Sales rose 5%.", "E2"),
    )
    answer, _ = await _judged(draft, draft)
    assert [f.candidate for f in answer.facts] == ["Job cuts", "Sales growth"]


@pytest.mark.asyncio
async def test_one_candidate_left_is_only_part_of_an_answer() -> None:
    long_name = "It cut 220 jobs which is a lot of jobs"
    draft = _candidates((long_name, "It cut 220 jobs.", "E1"))
    answer, _ = await _judged(draft, draft)
    assert (answer.status, answer.missing) == ("partial_evidence", ONE_CANDIDATE)
    assert answer.facts[0].candidate is None


@pytest.mark.asyncio
async def test_two_risks_are_two_candidates() -> None:
    risks = (("Tariff risk", "It cut 220 jobs.", "E1"),)
    risks += (("Price risk", "Sales rose 5%.", "E2"),)
    _, llm = await _judged(_candidates(*risks))
    llm.generate.assert_awaited_once()


@pytest.mark.parametrize(
    ("first", "reason"),
    [
        (_candidates(("Job cuts", "It cut 220 jobs.", "E1")), "cannot settle"),
        (
            _candidates(
                ("Job cuts", "It cut 220 jobs.", "E1"),
                ("More job cuts", "It cut 12% of the workforce.", "E1"),
            ),
            "Facts 1 and 2 are about the same thing",
        ),
    ],
)
@pytest.mark.asyncio
async def test_one_candidate_or_the_same_one_twice_is_sent_back(
    first: DraftJudgement, reason: str
) -> None:
    answer, llm = await _judged(first, BOTH)
    assert len(answer.facts) == 2
    assert reason in llm.generate.await_args_list[1].args[0]


@pytest.mark.asyncio
async def test_an_ordinary_question_may_have_one_fact() -> None:
    answer, llm = await _write(_draft(("It cut 220 jobs.", ["E1"])))
    assert answer.judgement is None
    assert "asks for an opinion" not in llm.generate.await_args.args[0]
    llm.generate.assert_awaited_once()


class _Reader:
    """Reports the facts it is told to; stands in for the model's second reading."""

    def __init__(self, misread: set[str]) -> None:
        self.misread = misread
        self.asked: list[str] = []

    async def problem(self, sentence: str, passages: list[str]) -> str | None:
        self.asked.append(sentence)
        return "the figure is the total" if sentence in self.misread else None


def _with_reader(llm: AsyncMock, reader: _Reader) -> SecAnswerWriter:
    writer = _writer(llm)
    writer._figures = reader  # type: ignore[assignment]
    return writer


def _jobs_bundle() -> FilingEvidenceBundle:
    return _bundle(
        _excerpt(1, "c1").model_copy(update={"text": JOBS}),
        _excerpt(2, "c2").model_copy(update={"text": "Sales rose 5%."}),
    )


async def test_a_misread_figure_is_written_again_with_what_it_is() -> None:
    wrong = "One team lost 220 jobs."
    llm = AsyncMock()
    llm.generate.side_effect = [
        _draft((wrong, ["E1"])),
        _draft(("It cut 220 jobs.", ["E1"])),
    ]
    answer = await _with_reader(llm, _Reader({wrong})).write(_jobs_bundle())
    assert [f.text for f in answer.facts] == ["It cut 220 jobs."]
    assert answer.status == "answered"
    assert "Fact 1: the figure is the total" in llm.generate.await_args_list[1].args[0]


async def test_a_fact_misread_twice_goes_and_takes_the_reading_with_it() -> None:
    wrong = "One team lost 220 jobs."
    draft = _draft(
        ("Sales rose 5%.", ["E2"]), (wrong, ["E1"]), reading="One team could suffer."
    )
    llm = AsyncMock()
    llm.generate.side_effect = [draft, draft]
    reader = _Reader({wrong})
    answer = await _with_reader(llm, reader).write(_jobs_bundle())
    assert [f.text for f in answer.facts] == ["Sales rose 5%."]
    assert answer.reading is None
    assert any("the figure is the total" in note for note in answer.notes)


async def test_a_fact_code_rejects_is_not_read() -> None:
    llm = AsyncMock()
    llm.generate.side_effect = [
        _draft(("It cut 230 jobs.", ["E1"])),
        _draft(("It cut 220 jobs.", ["E1"])),
    ]
    reader = _Reader(set())
    await _with_reader(llm, reader).write(_jobs_bundle())
    assert reader.asked == ["It cut 220 jobs."]
