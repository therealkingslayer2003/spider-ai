from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any

import pytest

from app.agents.sec_analyst.search import SearchPhrases, SecAnalystSearch, merge_by_rank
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
        text=f"Passage {chunk_id}",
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
    def __init__(self, phrases: list[str] | None) -> None:
        self.phrases = phrases
        self.prompts: list[str] = []

    async def generate(self, message: str, **_: Any) -> SearchPhrases:
        self.prompts.append(message)
        if self.phrases is None:
            raise RuntimeError("model is down")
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
    assert "10-Q filed 2026-12-17, period ended 2026-09-30" in model.prompts[0]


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
    result = await _search(_Retrieval({}), _Model([])).with_table_units(bundle)
    assert [item.table_unit for item in result.excerpts] == ["thousands", "", ""]
