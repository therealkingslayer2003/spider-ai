from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from app.agents.sec_analyst.search import (
    ForecastSubject,
    QuestionKind,
    SearchPhrases,
    SecAnalystSearch,
    merge_by_rank,
    phrases_schema,
    with_table_titles,
    with_table_units,
    with_tables_above,
    without_filing_name,
)
from app.agents.sec_analyst.topics import (
    OPINION_TOPICS,
    TOPICS_VERSION,
    best_per_topic,
)
from app.domain.schemas.thesis_rag import (
    FilingChunk,
    FilingCorpusManifest,
    FilingCorpusVersion,
    FilingDocument,
    FilingDocumentVersion,
    FilingEvidenceBundle,
    FilingEvidenceExcerpt,
    FilingEvidenceSource,
    FilingRetrievalRequest,
)

AS_OF = datetime(2026, 12, 17, tzinfo=UTC)
URL = "https://www.sec.gov/Archives/edgar/data/123/1/report.htm"
VERSION = FilingDocumentVersion(document_id="doc-1", content_sha256="a" * 64)
QUESTION = "Are more people buying?"


def _request(top_k: int = 2) -> FilingRetrievalRequest:
    return FilingRetrievalRequest(
        research_id="r",
        question=QUESTION,
        asset="TEST",
        issuer_cik="0000000123",
        as_of=AS_OF,
        corpus=FilingCorpusVersion(corpus_id="c", index_version="i"),
        top_k=top_k,
    )


def _excerpt(rank: int, chunk_id: str) -> FilingEvidenceExcerpt:
    return FilingEvidenceExcerpt(
        rank=rank,
        chunk_id=chunk_id,
        text=f"Passage {chunk_id} says that revenue rose.",
        retrieval_distance=0.1,
        source=FilingEvidenceSource(
            document=VERSION,
            accession_number="0000000123-26-000001",
            filename="report.htm",
            form="10-Q",
            source_url=URL,
            published_at=AS_OF,
            report_period_end=date(2026, 9, 30),
            section_path=["Results"],
            source_locator="body",
        ),
    )


class _Reranker:
    version = "fake"

    def __init__(self, best: str | None) -> None:
        self.best = best
        self.passages: list[str] = []

    async def score(self, question: str, passages: Sequence[str]) -> list[float]:
        assert question == QUESTION
        self.passages = list(passages)
        if self.best is None:
            raise RuntimeError("model file is missing")
        return [float(self.best in passage) for passage in passages]


class _Retrieval:
    ranking_version = "r"

    def __init__(self, results: dict[str, list[str]]) -> None:
        self.results = results
        self.requests: list[FilingRetrievalRequest] = []

    async def retrieve(self, request: FilingRetrievalRequest) -> FilingEvidenceBundle:
        self.requests.append(request)
        ids = self.results[request.question][: request.top_k]
        return FilingEvidenceBundle(
            request=request,
            parser_version="p",
            splitter_version="s",
            embedding_version="e",
            excerpts=[_excerpt(rank, item) for rank, item in enumerate(ids, 1)],
        )


class _Metadata:
    async def get_ready_manifest(self, corpus_id: str) -> FilingCorpusManifest | None:
        return FilingCorpusManifest(
            corpus_id="c",
            asset="TEST",
            issuer_cik="0000000123",
            as_of=AS_OF,
            documents=[VERSION],
            index_version="i",
            status="ready",
        )

    async def get_corpus_chunks(self, corpus_id: str) -> list[FilingChunk]:
        return [
            FilingChunk(
                chunk_id="heading",
                document=VERSION,
                text="(in thousands)",
                position=0,
                source_locator="body",
                token_count=1,
                parser_version="p",
                splitter_version="s",
            )
        ]

    async def get_document(self, version: FilingDocumentVersion) -> FilingDocument:
        return FilingDocument(
            document_id=version.document_id,
            content_sha256=version.content_sha256,
            issuer_cik="0000000123",
            accession_number="0000000123-26-000001",
            filename="report.htm",
            form="10-Q",
            source_url=URL,
            published_at=AS_OF,
            report_period_end=date(2026, 9, 30),
            raw_file_ref="raw/report.htm",
        )


class _Model:
    def __init__(
        self, phrases: list[str] | None, kind: str = "amount", subject: str = "sales"
    ) -> None:
        self.phrases = phrases
        self.kind = kind
        self.subject = subject
        self.prompts: list[str] = []

    async def generate(self, message: str, *, response_schema: type) -> Any:
        self.prompts.append(message)
        if self.phrases is None:
            raise RuntimeError("model is down")
        if response_schema is QuestionKind:
            return QuestionKind(kind=self.kind)  # type: ignore[arg-type]
        if response_schema is ForecastSubject:
            return ForecastSubject(subject=self.subject)  # type: ignore[arg-type]
        return SearchPhrases(phrases=self.phrases)


def _search(
    retrieval: _Retrieval, model: _Model, *, phrases: int = 3
) -> SecAnalystSearch:
    return SecAnalystSearch(
        retrieval,  # type: ignore[arg-type]
        _Metadata(),  # type: ignore[arg-type]
        model,  # type: ignore[arg-type]
        phrases=phrases,
        phrase_top_k=20,
        question_weight=2,
        question_slots=1,
        opinion_question_passages=1,
    )


async def test_passages_found_only_by_a_phrase_are_returned() -> None:
    retrieval = _Retrieval(
        {QUESTION: ["a", "b"], "active buyers": ["x", "a"], "buyer growth": ["x"]}
    )
    model = _Model([" active  buyers ", "active buyers", "buyer growth"])
    bundle = await _search(retrieval, model).search(_request(top_k=3))

    # Duplicates are dropped, and each wording is searched deeper than top_k.
    assert [r.question for r in retrieval.requests] == [
        QUESTION,
        "active buyers",
        "buyer growth",
    ]
    assert {r.top_k for r in retrieval.requests} == {20}
    assert [e.chunk_id for e in bundle.excerpts] == ["a", "x", "b"]
    assert [e.rank for e in bundle.excerpts] == [1, 2, 3]
    # The answer step must see the user's question, never a rewording.
    assert bundle.request == _request(top_k=3)
    assert "10-Q filed 2026-12-17, period ended 2026-09-30" in model.prompts[1]


async def test_an_opinion_question_searches_the_topics_too() -> None:
    retrieval = _Retrieval(
        {
            **{topic: ["segments"] for topic in OPINION_TOPICS},
            QUESTION: ["a", "b"],
            "customer concentration": ["x"],
            OPINION_TOPICS[4]: ["customers", "ignored"],
        }
    )
    model = _Model(["customer concentration"], kind="opinion")
    bundle = await _search(retrieval, model).search(_request())
    # The answer step reads the kind from the request, so saved passages keep it too.
    assert bundle.request.judgement
    assert "asks for an opinion" in model.prompts[1]
    # Every topic keeps its best; the vague question adds its own but ranks nothing.
    assert [e.chunk_id for e in bundle.excerpts] == ["segments", "customers", "a"]
    assert [e.rank for e in bundle.excerpts] == [1, 2, 3]
    assert bundle.ranking_version.endswith(TOPICS_VERSION)


@pytest.mark.parametrize(
    ("kind", "subject", "declined"),
    [
        ("forecast", "stock_price", True),
        # "Will it buy back shares?" may be answered from what the company says.
        ("forecast", "payout", False),
        # "How could margins affect the share price?" is no forecast.
        ("consequence", "stock_price", False),
    ],
)
async def test_only_a_share_price_forecast_is_marked(
    kind: str, subject: str, declined: bool
) -> None:
    model = _Model(["revenue"], kind=kind, subject=subject)
    retrieval = _Retrieval({QUESTION: ["a"], "revenue": ["a"]})
    bundle = await _search(retrieval, model).search(_request())
    assert bundle.request.share_price_forecast is declined
    # What is declined anyway is not searched in other words.
    assert (len(retrieval.requests) == 1) is declined


def test_an_older_report_may_give_risks_but_not_figures() -> None:
    def filed(chunk_id: str, form: str, day: int) -> FilingEvidenceExcerpt:
        item = _excerpt(1, chunk_id)
        source = item.source.model_copy(
            update={
                "form": form,
                "accession_number": f"0000000123-26-0000{day:02d}",
                "published_at": datetime(2026, 12, day, tzinfo=UTC),
            }
        )
        return item.model_copy(update={"source": source})

    annual = filed("annual", "10-K", 1)
    quarter = filed("quarter", "10-Q", 5)
    release = filed("release", "8-K", 9)
    everything = [annual, release, quarter]
    # A press release filed later is not the newest report.
    assert [e.chunk_id for e in best_per_topic([everything], [])] == [
        "quarter",
        "release",
    ]
    assert [e.chunk_id for e in best_per_topic([], [everything])] == [
        "quarter",
        "annual",
    ]
    # The newest report is the same for every topic, also where it has no passage.
    assert best_per_topic([[annual]], [[quarter]]) == [quarter]
    assert best_per_topic([[release]], [[]]) == [release]


async def test_a_failing_model_falls_back_to_the_plain_question() -> None:
    retrieval = _Retrieval({QUESTION: ["a", "b", "c"]})
    bundle = await _search(retrieval, _Model(None)).search(_request())
    assert [e.chunk_id for e in bundle.excerpts] == ["a", "b"]
    assert [r.question for r in retrieval.requests] == [QUESTION]


async def test_zero_phrases_never_calls_the_model() -> None:
    model = _Model(["active buyers"])
    retrieval = _Retrieval({QUESTION: ["a"]})
    await _search(retrieval, model, phrases=0).search(_request())
    assert model.prompts == []


@pytest.mark.parametrize(("weight", "first"), [(1.0, "y"), (3.0, "q")])
def test_question_weight_decides_ties_with_phrases(weight: float, first: str) -> None:
    question = [_excerpt(1, "q")]
    phrases = [[_excerpt(1, "y")], [_excerpt(1, "y")]]
    merged = merge_by_rank(
        [question, *phrases], weights=[weight, 1, 1], keep=0, limit=1
    )
    assert [e.chunk_id for e in merged] == [first]


def test_phrases_cannot_push_out_the_questions_best_passages() -> None:
    question = [_excerpt(rank, item) for rank, item in enumerate("abc", 1)]
    phrases = [[_excerpt(1, "x"), _excerpt(2, "y")] for _ in range(3)]
    merged = merge_by_rank([question, *phrases], weights=[1, 1, 1, 1], keep=2, limit=4)
    assert [e.chunk_id for e in merged] == ["a", "b", "x", "y"]


def _reranked(retrieval: _Retrieval, reranker: _Reranker) -> SecAnalystSearch:
    return SecAnalystSearch(
        retrieval,  # type: ignore[arg-type]
        _Metadata(),  # type: ignore[arg-type]
        _Model([]),  # type: ignore[arg-type]
        phrases=0,
        phrase_top_k=1,
        question_weight=2,
        question_slots=1,
        opinion_question_passages=1,
        reranker=reranker,
        rerank_candidates=3,
    )


async def test_the_reranker_can_lift_a_passage_from_below_the_final_places() -> None:
    retrieval = _Retrieval({QUESTION: ["a", "b", "c", "d"]})
    reranker = _Reranker("Passage c")
    bundle = await _reranked(retrieval, reranker).search(_request(top_k=2))
    assert [e.chunk_id for e in bundle.excerpts] == ["c", "a"]
    assert [e.rank for e in bundle.excerpts] == [1, 2]
    # It reads only the candidates, each with where it comes from.
    assert len(reranker.passages) == 3
    assert reranker.passages[0].startswith("TEST 10-Q filed 2026-12-17. Results\n")
    assert "rerank-fake-c3" in bundle.ranking_version


async def test_a_failing_reranker_keeps_the_search_order() -> None:
    retrieval = _Retrieval({QUESTION: ["a", "b", "c", "d"]})
    bundle = await _reranked(retrieval, _Reranker(None)).search(_request(top_k=2))
    assert [e.chunk_id for e in bundle.excerpts] == ["a", "b"]


@pytest.mark.asyncio
async def test_a_table_without_its_heading_gets_the_filings_unit() -> None:
    texts = ["Sales | 5,568", "(in millions) | Sales | 5", "Sales rose."]
    bundle = FilingEvidenceBundle(
        request=_request(),
        parser_version="p",
        splitter_version="s",
        embedding_version="e",
        excerpts=[
            _excerpt(rank, text).model_copy(update={"text": text})
            for rank, text in enumerate(texts, 1)
        ],
    )
    result = await _search(_Retrieval({}), _Model([])).complete(bundle)
    assert [item.table_unit for item in result.excerpts] == ["thousands", "", ""]


def _chunk(position: int, text: str, section: str = "Results") -> FilingChunk:
    return FilingChunk(
        chunk_id=f"c{position}",
        document=VERSION,
        text=text,
        section_path=[section],
        position=position,
        source_locator=f"row-{position}",
        token_count=1,
        parser_version="p",
        splitter_version="s",
    )


def _found(chunk: FilingChunk, rank: int) -> FilingEvidenceExcerpt:
    return _excerpt(rank, chunk.chunk_id).model_copy(update={"text": chunk.text})


TABLE = "Sales | 2026 | 2025\nStates | 1,146 | 633\nFirms | 1,168 | 548"


def test_a_paragraph_brings_the_table_it_discusses() -> None:
    table = _chunk(1, TABLE)
    changes = _chunk(2, "Sales to states increased by $513 million.")
    other = _chunk(3, "Costs rose.")
    result = with_tables_above(
        [_found(other, 1), _found(changes, 2)], [table, changes, other]
    )
    assert [(e.rank, e.chunk_id) for e in result] == [(1, "c3"), (2, "c1"), (3, "c2")]
    assert (result[1].text, result[1].source.source_locator) == (TABLE, "row-1")
    # Doing it again adds nothing.
    again = with_tables_above(result, [table, changes, other])
    assert [e.chunk_id for e in again] == ["c3", "c1", "c2"]


@pytest.mark.parametrize(
    "above", [_chunk(1, "Only words."), _chunk(1, TABLE, "Risks"), _chunk(0, TABLE)]
)
def test_only_the_table_right_above_in_the_same_section_is_added(
    above: FilingChunk,
) -> None:
    changes = _chunk(2, "Sales increased by $513 million.")
    result = with_tables_above([_found(changes, 1)], [above, changes])
    assert [e.chunk_id for e in result] == ["c2"]


TITLE = "ACME INC.\nSUPPLEMENTAL DATA - NET REVENUES\n(In millions)"


def _titled(*chunks: FilingChunk) -> tuple[str, str]:
    """Title and unit of the last chunk, in a filing that mostly uses thousands."""
    rest = [_chunk(90 + i, "(in thousands)") for i in range(9)]
    found = [_found(chunks[-1], 1)]
    [item] = with_table_units(
        with_table_titles(found, chunks), [*rest, *chunks[:-1], chunks[-1]]
    )
    return item.table_title, item.table_unit


def test_a_table_gets_back_the_title_and_unit_printed_above_it() -> None:
    title = "ACME INC. SUPPLEMENTAL DATA - NET REVENUES (In millions)"
    assert _titled(_chunk(1, TITLE), _chunk(2, TABLE)) == (title, "millions")
    # A page number may stand in between, and a long table may be in two passages.
    assert _titled(_chunk(1, TITLE), _chunk(2, "61"), _chunk(3, TABLE))[0] == title
    second = _chunk(3, "Sales | 2026 | 2025\nCities | 1,020 | 480")
    assert _titled(_chunk(1, TITLE), _chunk(2, TABLE), second)[0] == title


@pytest.mark.parametrize(
    "above",
    [
        _chunk(1, "Sales to states rose because of new contracts."),
        _chunk(1, TITLE, "Risks"),
        _chunk(1, "Costs | 2026 | 2025\nRent | 1,146 | 633"),
    ],
)
def test_only_a_title_right_above_the_table_is_its_title(above: FilingChunk) -> None:
    chunks = [_chunk(0, TITLE), above, _chunk(2, TABLE)]
    assert _titled(*chunks) == ("", "thousands")


async def test_empty_passages_and_copies_leave_their_place_to_others() -> None:
    texts = {
        "header": "Notes to Consolidated Financial Statements\nAcme Inc.",
        "legal": "Our results may differ from what we expect for many reasons.",
        "copy": "Our results may differ from what we expect for many reasons.\n7",
        "answer": "Our ten largest customers made up 42% of net sales.",
    }

    class Retrieval(_Retrieval):
        async def retrieve(self, request):
            bundle = await super().retrieve(request)
            return bundle.model_copy(
                update={
                    "excerpts": [
                        e.model_copy(update={"text": texts[e.chunk_id]})
                        for e in bundle.excerpts
                    ]
                }
            )

    search = _search(Retrieval({QUESTION: list(texts)}), _Model([]), phrases=0)
    bundle = await search.search_wordings(_request(top_k=2), [])
    assert [(e.rank, e.chunk_id) for e in bundle.excerpts] == [
        (1, "legal"),
        (2, "answer"),
    ]


async def test_search_labels_the_passages_it_returns() -> None:
    class Labeller:
        async def label(self, excerpts):
            return [e.model_copy(update={"labelled_text": "L"}) for e in excerpts]

    search = SecAnalystSearch(
        _Retrieval({QUESTION: ["a", "b"]}),
        _Metadata(),
        _Model([]),
        phrases=0,
        phrase_top_k=2,
        question_weight=2,
        question_slots=1,
        opinion_question_passages=1,
        table_labeller=Labeller(),
    )
    bundle = await search.search(_request(top_k=1))
    assert [(e.chunk_id, e.labelled_text) for e in bundle.excerpts] == [("a", "L")]


def test_the_reply_format_requires_every_phrase() -> None:
    schema = phrases_schema(2).model_json_schema()["properties"]["phrases"]

    assert (schema["minItems"], schema["maxItems"]) == (2, 2)
    with pytest.raises(ValidationError):
        phrases_schema(2)(phrases=["only one"])


@pytest.mark.parametrize(
    "phrase, expected",
    [
        ("major customers disclosed in the 10-K", "major customers"),
        ("customers listed in the 8-K filing", "customers"),
        ("largest suppliers in the annual report", "largest suppliers"),
        # Nothing but the filing's name, or a word that only looks like one.
        ("in the 10-K", "in the 10-K"),
        ("changes in the reporting currency", "changes in the reporting currency"),
        ("cash from operations in the quarter", "cash from operations in the quarter"),
    ],
)
def test_a_phrase_does_not_name_the_filing(phrase: str, expected: str) -> None:
    assert without_filing_name(phrase) == expected
