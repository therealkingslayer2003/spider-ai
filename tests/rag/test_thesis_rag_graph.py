"""Compiled graph checks use isolated stores and frozen external responses."""

from datetime import UTC, date, datetime
from pathlib import Path
from typing import cast

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import HttpUrl

from app.agents.asset_thesis.rag.analysis import SecFilingAnalyticalGenerator
from app.agents.asset_thesis.rag.chroma_index import ChromaFilingVectorIndex
from app.agents.asset_thesis.rag.context_builder import SecFilingContextBuilder
from app.agents.asset_thesis.rag.graph import SecFilingRagGraph
from app.agents.asset_thesis.rag.html_parser import SecHtmlFilingParser
from app.agents.asset_thesis.rag.identity import make_document_id
from app.agents.asset_thesis.rag.raw_store import FileRawFilingStore
from app.agents.asset_thesis.rag.retrieval import SecFilingRetrievalService
from app.agents.asset_thesis.rag.services import SecFilingIngestionService
from app.agents.asset_thesis.rag.storage import FilingCorpusStorageService
from app.domain.schemas.asset_thesis import ThesisClaim
from app.domain.schemas.thesis_rag import (
    FilingCorpusManifest,
    FilingDocument,
    FilingEvidenceBundle,
    FilingGenerationResult,
    FilingPackedContext,
    FilingResearchAnswer,
)
from app.infrastructure.db.database import Database
from app.infrastructure.db.filing_metadata_repository import SqlFilingMetadataRepository
from app.llm.base import BaseChatModelClient
from app.llm.prompts.thesis_filing_prompt_builder import ThesisFilingPromptBuilder
from app.llm.tokenization import EstimatedChatTokenCounter
from tests.rag.test_thesis_rag_ingestion import FakeEncoder, embeddings, splitter


class FrozenAnswerModel:
    def __init__(self) -> None:
        self.calls = 0
        self.fail_once = False

    async def generate(self, prompt, *, response_schema):
        self.calls += 1
        if self.fail_once:
            self.fail_once = False
            raise RuntimeError("frozen provider interruption")
        assert "Quarterly revenue was $7 million" in prompt
        assert response_schema is FilingResearchAnswer
        return FilingResearchAnswer(
            status="answered",
            answer=ThesisClaim(text="Revenue was $7 million.", evidence_ids=["E1"]),
        )


class CountingIndex(ChromaFilingVectorIndex):
    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.upserts = 0

    async def upsert(self, corpus, vectors):
        self.upserts += 1
        await super().upsert(corpus, vectors)


async def make_workflow(tmp_path: Path, *, fail_generation: bool = False):
    database = Database(tmp_path / "filings.sqlite")
    metadata = SqlFilingMetadataRepository(database)
    raw_store = FileRawFilingStore(tmp_path / "raw")
    index = CountingIndex(tmp_path / "chroma")
    encoder = FakeEncoder()
    embedding = embeddings(encoder)
    storage = FilingCorpusStorageService(raw_store, metadata, index)
    ingestion = SecFilingIngestionService(
        storage, SecHtmlFilingParser(), splitter(), embedding
    )
    retrieval = SecFilingRetrievalService(metadata, embedding, index)
    prompts = ThesisFilingPromptBuilder()
    counter = EstimatedChatTokenCounter("frozen-chat")
    context = SecFilingContextBuilder(
        counter,
        prompts,
        context_window_tokens=4096,
        reserved_output_tokens=400,
        safety_margin_tokens=512,
    )
    model = FrozenAnswerModel()
    model.fail_once = fail_generation
    generation = SecFilingAnalyticalGenerator(
        cast(BaseChatModelClient, model),
        prompts,
        counter,
        model_version="frozen-chat-v1",
    )
    graph = SecFilingRagGraph(
        ingestion,
        retrieval,
        context,
        generation,
        metadata,
        raw_store,
        checkpointer=InMemorySaver(),
    )
    document = FilingDocument(
        document_id=make_document_id(
            "0000000001", "0000000001-26-000001", "quarter.htm"
        ),
        issuer_cik="0000000001",
        accession_number="0000000001-26-000001",
        filename="quarter.htm",
        form="10-Q",
        source_url=HttpUrl("https://www.sec.gov/Archives/edgar/data/1/quarter.htm"),
        published_at=datetime(2026, 7, 30, tzinfo=UTC),
        report_period_end=date(2026, 6, 30),
    )
    raw = (
        b"<html><body><h2>Item 2. Results</h2>"
        b"<p>Quarterly revenue was $7 million.</p></body></html>"
    )
    version = await storage.store_document(document, raw)
    state = {
        "asset": "TEST",
        "issuer_cik": "0000000001",
        "research_id": "research-frozen-1",
        "as_of": datetime(2026, 7, 31, tzinfo=UTC),
        "selected_documents": [version.model_dump(mode="json")],
        "question": "What was quarterly revenue?",
        "top_k": 1,
        "task": "answer",
    }
    return database, metadata, index, encoder, model, graph, state


@pytest.mark.asyncio
async def test_compiled_graph_preserves_selection_and_source(tmp_path: Path) -> None:
    database, metadata, index, encoder, model, graph, state = await make_workflow(
        tmp_path
    )
    try:
        config = {"configurable": {"thread_id": "normal"}}
        result = await graph.ainvoke(state, config=config)
        corpus = FilingCorpusManifest.model_validate(result["corpus"])
        retrieval = FilingEvidenceBundle.model_validate(result["retrieval"])
        context = FilingPackedContext.model_validate(result["context"])
        generation = FilingGenerationResult.model_validate(result["generation"])
        assert result["research_id"] == state["research_id"]
        assert result["selected_documents"] == state["selected_documents"]
        assert corpus.status == "ready"
        assert retrieval.excerpts[0].source.filename == "quarter.htm"
        assert retrieval.excerpts[0].source.source_locator
        assert context.citations["E1"].chunk_id == (retrieval.excerpts[0].chunk_id)
        assert generation.references["E1"].source_locator
        assert generation.answer.answer is not None
        assert model.calls == 1
        assert index.upserts == 1
        assert encoder.calls == 2  # document batch and research query
        assert {
            (edge.source, edge.target) for edge in graph.graph.get_graph().edges
        } == {
            ("__start__", "prepare_corpus"),
            ("prepare_corpus", "retrieve"),
            ("retrieve", "build_context"),
            ("build_context", "generate"),
            ("generate", "__end__"),
        }
        assert graph.graph.get_state(config).next == ()
        assert len(await metadata.get_indexed_chunk_ids(corpus.corpus_id)) == 1
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_compiled_graph_resumes_failed_generation_without_reindexing(
    tmp_path: Path,
) -> None:
    database, metadata, index, encoder, model, graph, state = await make_workflow(
        tmp_path, fail_generation=True
    )
    try:
        config = {"configurable": {"thread_id": "recovery"}}
        with pytest.raises(RuntimeError, match="frozen provider interruption"):
            await graph.ainvoke(state, config=config)
        interrupted = graph.graph.get_state(config)
        assert interrupted.next == ("generate",)
        assert interrupted.values["research_id"] == state["research_id"]
        assert interrupted.values["selected_documents"] == state["selected_documents"]
        corpus_id = interrupted.values["corpus"]["corpus_id"]
        chunk_ids = await metadata.get_indexed_chunk_ids(corpus_id)
        assert len(chunk_ids) == 1
        upserts, embedding_calls = index.upserts, encoder.calls
        resumed = await graph.ainvoke(None, config=config)
        assert resumed["generation"]["answer"]["status"] == "answered"
        assert model.calls == 2
        assert index.upserts == upserts
        assert encoder.calls == embedding_calls
        assert await metadata.get_indexed_chunk_ids(corpus_id) == chunk_ids
        assert graph.graph.get_state(config).next == ()
    finally:
        await database.close()
