"""Filing search: scope, ranking and reranking."""

from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.filings.embeddings import OllamaFilingEmbeddingGenerator
from app.filings.identity import make_index_version
from app.filings.reranking import (
    FilingCandidateMatch,
    HybridFilingCandidateRanker,
    LexicalFilingReranker,
)
from app.filings.retrieval import (
    NoVectorsFoundError,
    SecFilingRetrievalService,
)
from app.filings.schemas import (
    FilingCorpusVersion,
    FilingDocument,
    FilingDocumentVersion,
    FilingVectorMatch,
)
from app.llm.tokenization import (
    NomicTokenCounter,
)
from tests.filings.samples import (
    AS_OF,
    CORPUS,
    VERSION,
    FakeEmbeddings,
    FakeIndex,
    FakeMetadata,
    make_chunk,
    make_document,
    make_request,
    make_retriever,
)


class _Tokenizer:
    def encode(
        self, text: str, *, add_special_tokens: bool, truncation: bool
    ) -> list[int]:
        assert truncation is False
        count = len(text.split()) + (2 if add_special_tokens else 0)
        return list(range(count))


class _OllamaEmbeddingsClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str], bool]] = []

    async def embed(self, *, model: str, input: list[str], truncate: bool) -> Any:
        self.calls.append((model, input, truncate))
        return SimpleNamespace(embeddings=[[1.0, 0.0] for _ in input])


@pytest.mark.asyncio
async def test_retrieval_enforces_scope_and_preserves_rank_with_one_content_read() -> (
    None
):
    metadata, embeddings, index = FakeMetadata(), FakeEmbeddings(), FakeIndex()
    result = await make_retriever(metadata, embeddings, index).retrieve(make_request())
    assert [item.chunk_id for item in result.excerpts] == ["chunk-1", "chunk-0"]
    assert [item.rank for item in result.excerpts] == [1, 2]
    assert [item.retrieval_distance for item in result.excerpts] == [0.1, 0.8]
    assert result.excerpts[0].text == metadata.chunks[1].text
    assert result.excerpts[0].source.report_period_end == date(2026, 6, 30)
    assert result.excerpts[0].source.section_path == ["Note 3. Revenue"]
    assert metadata.chunk_reads == [["chunk-1", "chunk-0"]]
    assert embeddings.queries == ["What drives revenue?"]
    assert index.calls == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("exhibit", "expected"),
    [
        # EX-1 covers EX-1.1 but not EX-10, and never hides a filing's own text.
        ("EX-1.1", ["chunk-0", "chunk-2"]),
        ("EX-10.1", ["chunk-1", "chunk-0"]),
        (None, ["chunk-1", "chunk-0"]),
    ],
)
async def test_skipped_exhibits_leave_room_for_other_passages(
    exhibit: str | None, expected: list[str]
) -> None:
    legal = VERSION.model_copy(update={"document_id": "legal"})

    class Metadata(FakeMetadata):
        async def get_document(self, version: FilingDocumentVersion) -> FilingDocument:
            if version == legal:
                return make_document(document_id="legal", exhibit_type=exhibit)
            return self.document

    metadata, index = Metadata(), FakeIndex()
    metadata.manifest = metadata.manifest.model_copy(
        update={"documents": [VERSION, legal]}
    )
    metadata.chunks[1] = metadata.chunks[1].model_copy(update={"document": legal})
    index.matches.append(FilingVectorMatch(chunk_id="chunk-2", distance=0.9))
    service = SecFilingRetrievalService(
        metadata, FakeEmbeddings(), index, skip_exhibits=["EX-1"]
    )
    result = await service.retrieve(make_request())
    assert [item.chunk_id for item in result.excerpts] == expected
    assert service.ranking_version == "dense-v1+skip-EX-1"


@pytest.mark.asyncio
async def test_reranking_prefers_matching_metric_and_period_after_dense_search() -> (
    None
):
    metadata, embeddings, index = FakeMetadata(), FakeEmbeddings(), FakeIndex()
    metadata.chunks = [
        make_chunk(0, "Revenue recognized from obligations for three months was $10."),
        make_chunk(
            1,
            "Three Months Ended June 30, | 2026\n"
            "Net revenue | $ | 100\nOperating income | $ | 50",
        ),
        make_chunk(2, "Six months ended June 30, 2026: other financial highlights."),
    ]
    index.matches = [
        FilingVectorMatch(chunk_id="chunk-0", distance=0.1),
        FilingVectorMatch(chunk_id="chunk-1", distance=0.2),
        FilingVectorMatch(chunk_id="chunk-2", distance=0.3),
    ]
    request = make_request(
        question="What was net revenue for three months ended June 30, 2026?",
        top_k=1,
    )
    dense = await make_retriever(metadata, embeddings, index).retrieve(request)
    assert [item.chunk_id for item in dense.excerpts] == ["chunk-0"]
    reranked = await SecFilingRetrievalService(
        metadata,
        embeddings,
        index,
        reranker=LexicalFilingReranker(dense_weight=0.2, numeric_table_bonus=0.0),
        candidate_k=3,
    ).retrieve(request)
    assert [item.chunk_id for item in reranked.excerpts] == ["chunk-1"]
    assert reranked.excerpts[0].retrieval_distance == 0.2
    assert reranked.ranking_version == "dense-lexical-v5-d0.2"
    assert metadata.chunk_reads == [["chunk-0"], ["chunk-0", "chunk-1", "chunk-2"]]


def test_reranker_recovers_quarterly_category_table_for_compound_question() -> None:
    question = (
        "Describe Example Corp's two revenue categories and their Q2 2026 "
        "contribution and growth drivers."
    )
    passages = [
        "Revenue growth drivers for the six months ended 2026.",
        "Three Months Ended June 30, 2026: operating income increased.",
        "Revenue recognized from obligations in Q2 2026 was $20 million.",
        "Three Months Ended June 30, | 2026 | 2025\n"
        "(in millions)\nNet revenue by category:\n"
        "Payment network | $ | 120 | $ | 100\n"
        "Value-added services | 80 | 70",
        "Net revenue growth drivers for the second quarter of 2026.",
    ]
    matches = [
        FilingVectorMatch(chunk_id=f"chunk-{i}", distance=0.1 + i / 10)
        for i in range(len(passages))
    ]
    chunks = {f"chunk-{i}": make_chunk(i, text) for i, text in enumerate(passages)}
    ranked = LexicalFilingReranker(dense_weight=0.2, numeric_table_bonus=0.0).rerank(
        question, matches, chunks
    )
    assert "chunk-3" in [item.chunk_id for item in ranked[:2]]
    other_period = LexicalFilingReranker(
        dense_weight=0.2, numeric_table_bonus=0.0
    ).rerank(
        "What drove revenue growth for the six months ended 2026?",
        matches,
        chunks,
    )
    assert other_period[0].chunk_id == "chunk-0"


def test_reranker_version_tracks_dense_weight() -> None:
    assert LexicalFilingReranker(dense_weight=0.2, numeric_table_bonus=0.0).version != (
        LexicalFilingReranker(dense_weight=0.2000001, numeric_table_bonus=0.0).version
    )
    with pytest.raises(ValueError, match="between zero and one"):
        LexicalFilingReranker(dense_weight=1.1, numeric_table_bonus=0.0)


def test_numeric_table_bonus_preserves_data_table_in_final_results() -> None:
    question = "What were AWS net sales in Q2 2026 compared with Q2 2025?"
    passages = [
        *["AWS net sales increased in Q2 2026 compared with Q2 2025. " * 4] * 6,
        *["International net sales rose in Q2 2026 compared with Q2 2025. " * 4] * 4,
        *[
            "Three Months Ended June 30, | 2025 | 2026\n"
            "Net Sales:\nOther | 10,000 | 12,000\n"
            "International | 36,761 | 42,197"
        ]
        * 5,
        "Three Months Ended June 30, | 2025 | 2026\n"
        "Net Sales:\nAWS | 30,873 | 42,232\nInternational | 36,761 | 42,197",
    ]
    matches = [
        FilingVectorMatch(chunk_id=f"chunk-{i}", distance=0.1 + i / 10)
        for i in range(len(passages))
    ]
    chunks = {f"chunk-{i}": make_chunk(i, text) for i, text in enumerate(passages)}
    baseline = LexicalFilingReranker(dense_weight=0.4, numeric_table_bonus=0.0).rerank(
        question, matches, chunks
    )
    boosted = LexicalFilingReranker(dense_weight=0.4, numeric_table_bonus=0.15).rerank(
        question, matches, chunks
    )
    assert baseline[0].chunk_id == "chunk-0"
    assert boosted[0].chunk_id == "chunk-15"
    assert LexicalFilingReranker(dense_weight=0.2, numeric_table_bonus=0.0).version != (
        LexicalFilingReranker(dense_weight=0.2, numeric_table_bonus=0.15).version
    )
    qualitative = "What interchange-related litigation risks were reported?"
    assert LexicalFilingReranker(dense_weight=0.2, numeric_table_bonus=0.15).rerank(
        qualitative, matches, chunks
    ) == LexicalFilingReranker(dense_weight=0.2, numeric_table_bonus=0.0).rerank(
        qualitative, matches, chunks
    )


def test_quarter_shorthand_does_not_outrank_matching_table_period() -> None:
    passages = [
        "Other Income (Expense), Net was $1.1 billion in Q2 2025 and "
        "$53.4 billion in Q2 2026.",
        "Three Months Ended June 30, | 2025 | 2026\nNet Sales:\nAWS | 30,873 | 42,232",
    ]
    matches = [
        FilingVectorMatch(chunk_id=f"chunk-{index}", distance=0.2 + index / 100)
        for index in range(2)
    ]
    chunks = {
        f"chunk-{index}": make_chunk(index, text) for index, text in enumerate(passages)
    }
    ranked = LexicalFilingReranker(dense_weight=0.2, numeric_table_bonus=0.15).rerank(
        "What were AWS net sales in Q2 2026 compared with Q2 2025?",
        matches,
        chunks,
    )
    assert ranked[0].chunk_id == "chunk-1"


def test_hybrid_final_ranking_keeps_a_second_question_facet() -> None:
    question = "What export and long-term commitment risks did the issuer report?"
    texts = [
        "Export restrictions could reduce overseas sales and harm demand.",
        "Export licensing rules may limit overseas customer deliveries.",
        "Commitments expose the issuer to risk if demand falls; the payments "
        "may be difficult to reduce.",
    ]
    chunks = {f"chunk-{i}": make_chunk(i, text) for i, text in enumerate(texts)}
    candidates = [
        FilingCandidateMatch(chunk_id=f"chunk-{i}", distance=0.1 + i / 10)
        for i in range(len(texts))
    ]
    selector = HybridFilingCandidateRanker(
        lexical_k=3, dense_weight=0.2, rrf_k=60, facet_diversity=True
    )
    diversified = selector.diversify_final(question, candidates, candidates, chunks)
    assert [item.chunk_id for item in diversified] == [
        "chunk-0",
        "chunk-2",
        "chunk-1",
    ]
    baseline = HybridFilingCandidateRanker(
        lexical_k=3, dense_weight=0.2, rrf_k=60, facet_diversity=False
    )
    assert (
        baseline.diversify_final(question, candidates, candidates, chunks) == candidates
    )
    assert selector.version != baseline.version


def test_hybrid_second_clause_prefers_the_matching_risk_disclosure() -> None:
    question = (
        "What export restrictions and inventory charges were reported, "
        "and what risk arises from multi-year cloud and capacity commitments?"
    )
    chunks = {
        "chunk-0": make_chunk(0, "Export restrictions caused an inventory charge."),
        "chunk-1": make_chunk(1, "Cloud and capacity commitments span many years."),
        "chunk-2": make_chunk(
            2,
            "Cloud and capacity commitments pose a risk if future demand falls "
            "and the payments cannot be reduced.",
        ).model_copy(update={"section_path": ["Risk Factors"]}),
    }
    candidates = [
        FilingCandidateMatch(chunk_id=f"chunk-{i}", distance=0.1 + i / 10)
        for i in range(3)
    ]
    ranked = HybridFilingCandidateRanker(
        lexical_k=3, dense_weight=0.2, rrf_k=60, facet_diversity=True
    ).diversify_final(question, candidates, candidates, chunks)
    assert [item.chunk_id for item in ranked] == ["chunk-0", "chunk-2", "chunk-1"]


def test_compound_category_question_keeps_the_data_table() -> None:
    question = (
        "Describe the issuer's two revenue categories and their Q2 contribution "
        "and growth drivers."
    )
    texts = [
        "Growth in both payment network and value-added services drove revenue.",
        "Switched transactions and cross-border volume were key drivers.",
        "Note 3. Revenue categories are as follows:",
        "Three Months Ended June 30 | 2026 | 2025\n"
        "Net revenue by category:\n"
        "Payment network | $ | 5,451 | 4,945\n"
        "Value-added services | 3,826 | 3,188",
    ]
    chunks = {f"chunk-{i}": make_chunk(i, text) for i, text in enumerate(texts)}
    candidates = [
        FilingCandidateMatch(chunk_id=f"chunk-{i}", distance=None)
        for i in range(len(texts))
    ]
    ranker = HybridFilingCandidateRanker(
        lexical_k=4, dense_weight=0.5, rrf_k=60, facet_diversity=True
    )
    ranked = ranker.diversify_final(question, candidates, candidates, chunks)
    assert [item.chunk_id for item in ranked[:3]] == [
        "chunk-0",
        "chunk-3",
        "chunk-1",
    ]


def test_named_amount_question_places_amount_tables_before_growth_tables() -> None:
    question = (
        "How much quarterly revenue came from payment network and value-added services?"
    )
    texts = [
        "Payment network and value-added services drove quarterly revenue growth 14%.",
        "Payment network | 8% | Value-added services | 19%",
        "Other products | $ | 9,000 | $ | 8,000",
        "Three Months Ended June 30, 2026 | 2025\n"
        "($ in millions)\nPayment network | $ | 5,451 | 4,945\n"
        "Value-added services | 3,826 | 3,188",
        "Three Months Ended June 30, 2026 | 2025\n"
        "(in millions)\nPayment network | $ | 5,451 | 4,945\n"
        "Value-added services | 3,826 | 3,188",
    ]
    chunks = {f"chunk-{i}": make_chunk(i, text) for i, text in enumerate(texts)}
    candidates = [
        FilingCandidateMatch(chunk_id=f"chunk-{i}", distance=None)
        for i in range(len(texts))
    ]
    ranked = HybridFilingCandidateRanker(
        lexical_k=5, dense_weight=0.5, rrf_k=60, facet_diversity=True
    ).diversify_final(question, candidates, candidates, chunks)
    assert [item.chunk_id for item in ranked[:2]] == ["chunk-3", "chunk-4"]


def test_named_amount_promotion_does_not_apply_to_growth_question() -> None:
    question = "What drove quarterly revenue growth from payment network and services?"
    chunks = {
        "chunk-0": make_chunk(
            0, "Payment network and services growth came from volume."
        ),
        "chunk-1": make_chunk(
            1,
            "($ in millions)\nPayment network | $ | 5,451\nServices | 3,826",
        ),
    }
    candidates = [
        FilingCandidateMatch(chunk_id=f"chunk-{i}", distance=None) for i in range(2)
    ]
    ranked = HybridFilingCandidateRanker(
        lexical_k=2, dense_weight=0.5, rrf_k=60, facet_diversity=True
    ).diversify_final(question, candidates, candidates, chunks)
    assert ranked == candidates


def test_fiscal_period_bridge_requires_same_document_and_matching_table_date() -> None:
    texts = [
        "Three Months Ended | Six Months Ended\nJul 26, 2026 | Jul 27, 2025\n"
        "China (including Hong Kong) | 7,880 | 3,985",
        "Second Quarter of Fiscal Year 2027 Summary\n"
        "Three Months Ended Jul 26, 2026\nRevenue | 96,221",
        "Second Quarter of Fiscal Year 2027 Summary\n"
        "Three Months Ended Jul 27, 2025\nRevenue | 46,743",
        "Unrelated China export restrictions and licensing risk.",
    ]
    chunks = {f"chunk-{i}": make_chunk(i, text) for i, text in enumerate(texts)}
    chunks["chunk-2"] = chunks["chunk-2"].model_copy(
        update={
            "document": FilingDocumentVersion(
                document_id="another", content_sha256="b" * 64
            )
        }
    )
    candidates = [
        FilingCandidateMatch(chunk_id=f"chunk-{i}", distance=None) for i in (0, 2, 3, 1)
    ]
    ranker = HybridFilingCandidateRanker(
        lexical_k=4, dense_weight=0.5, rrf_k=60, facet_diversity=True
    )
    ranked = ranker.diversify_final(
        "How much Q2 FY2027 revenue came from customers in China?",
        candidates,
        candidates,
        chunks,
    )
    assert [item.chunk_id for item in ranked[:2]] == ["chunk-0", "chunk-1"]


def test_second_facet_does_not_displace_a_required_fiscal_period_bridge() -> None:
    chunks = {
        "chunk-0": make_chunk(
            0,
            "Compute & Networking | Graphics | Total\n"
            "Three Months Ended Jul 26, 2026\n"
            "Operating income | 62,696 | 3,899 | 66,595",
        ),
        "chunk-1": make_chunk(
            1,
            "Graphics segment operating income discussion without the period table.",
        ),
        "chunk-2": make_chunk(
            2,
            "Second Quarter of Fiscal Year 2027 Summary\n"
            "Three Months Ended Jul 26, 2026\nRevenue | 96,221",
        ),
    }
    candidates = [
        FilingCandidateMatch(chunk_id=f"chunk-{index}", distance=None)
        for index in range(3)
    ]
    ranked = HybridFilingCandidateRanker(
        lexical_k=3, dense_weight=0.5, rrf_k=60, facet_diversity=True
    ).diversify_final(
        "For Q2 FY2027, what were Compute & Networking and Graphics segment "
        "operating incomes?",
        candidates,
        candidates,
        chunks,
    )
    assert [item.chunk_id for item in ranked] == [
        "chunk-0",
        "chunk-2",
        "chunk-1",
    ]


@pytest.mark.asyncio
async def test_hybrid_retrieval_finds_lexical_only_chunk_without_fake_distance() -> (
    None
):
    metadata, embeddings, index = FakeMetadata(), FakeEmbeddings(), FakeIndex()
    metadata.chunks = [
        make_chunk(0, "Revenue from other products grew in the quarter."),
        make_chunk(1, "Operating expenses declined in the quarter."),
        make_chunk(2, "Three months ended June 30, 2026: AWS net sales were $42,232."),
    ]
    index.matches = [
        FilingVectorMatch(chunk_id="chunk-0", distance=0.1),
        FilingVectorMatch(chunk_id="chunk-1", distance=0.2),
    ]
    service = SecFilingRetrievalService(
        metadata,
        embeddings,
        index,
        candidate_k=3,
        hybrid_ranker=HybridFilingCandidateRanker(
            lexical_k=1, dense_weight=0.25, rrf_k=60, facet_diversity=False
        ),
    )
    result, candidates = await service.retrieve_with_candidates(
        make_request(
            question="What were AWS net sales for three months ended June 30, 2026?",
            top_k=1,
        )
    )
    assert result.excerpts[0].chunk_id == "chunk-2"
    assert result.excerpts[0].retrieval_distance is None
    assert candidates[0].chunk_id == "chunk-2"
    assert metadata.corpus_reads == [CORPUS.corpus_id]
    assert metadata.chunk_reads == []
    assert result.ranking_version.startswith("hybrid-rrf-v10")


@pytest.mark.asyncio
async def test_retrieval_rejects_wrong_scope_future_filing_and_embedding_version() -> (
    None
):
    metadata, embeddings, index = FakeMetadata(), FakeEmbeddings(), FakeIndex()
    service = make_retriever(metadata, embeddings, index)
    for changes in (
        {"issuer_cik": "0000000456"},
        {"asset": "OTHER"},
        {"corpus": FilingCorpusVersion(corpus_id="corpus-1", index_version="old")},
    ):
        with pytest.raises(ValueError, match="selection"):
            await service.retrieve(make_request(**changes))
    with pytest.raises(ValueError, match="published after the research as_of"):
        await service.retrieve(make_request(as_of=AS_OF - timedelta(days=1)))
    metadata.document = make_document(published_at=AS_OF + timedelta(days=1))
    with pytest.raises(RuntimeError, match="future document"):
        await service.retrieve(make_request())
    metadata.document = make_document()
    embeddings.version = "changed-weights"
    with pytest.raises(ValueError, match="embedding or context settings"):
        await service.retrieve(make_request())
    assert not embeddings.queries and index.calls == 0
    assert metadata.chunk_reads == []


@pytest.mark.asyncio
async def test_later_research_as_of_reuses_an_earlier_corpus() -> None:
    metadata, embeddings, index = FakeMetadata(), FakeEmbeddings(), FakeIndex()
    later = make_request(as_of=AS_OF + timedelta(days=30))

    result = await make_retriever(metadata, embeddings, index).retrieve(later)

    assert result.request.as_of == later.as_of
    assert result.excerpts
    assert all(item.source.published_at <= later.as_of for item in result.excerpts)


@pytest.mark.asyncio
async def test_empty_result_from_ready_index_is_an_error() -> None:
    metadata, embeddings, index = FakeMetadata(), FakeEmbeddings(), FakeIndex()
    index.matches = []
    with pytest.raises(NoVectorsFoundError, match="search returned no vectors"):
        await make_retriever(metadata, embeddings, index).retrieve(make_request())
    assert metadata.chunk_reads == []


@pytest.mark.asyncio
async def test_query_uses_one_nomic_prefix_and_matching_index_version(
    tmp_path: Path,
) -> None:
    client = _OllamaEmbeddingsClient()
    counter = NomicTokenCounter(tmp_path, tokenizer=_Tokenizer())
    embeddings = OllamaFilingEmbeddingGenerator(
        model="nomic-embed-text:v1.5",
        base_url="http://localhost:11434",
        model_revision="test-weight-revision",
        batch_size=2,
        max_input_chars=1600,
        max_input_tokens=450,
        token_counter=counter,
        client=client,
    )
    metadata, index = FakeMetadata(), FakeIndex()
    metadata.manifest.index_version = make_index_version(
        embedding_model_version=embeddings.version,
        parser_version="p1",
        splitter_version="s1",
    )
    request = make_request(
        corpus=FilingCorpusVersion(
            corpus_id="corpus-1", index_version=metadata.manifest.index_version
        ),
        question="search_query: revenue",
    )
    await make_retriever(metadata, embeddings, index).retrieve(request)
    assert client.calls == [("nomic-embed-text:v1.5", ["search_query: revenue"], False)]
