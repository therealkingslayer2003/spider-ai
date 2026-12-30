"""Fakes and sample passages for the filing search tests."""

from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from app.filings.chroma_index import ChromaFilingVectorIndex
from app.filings.embeddings import OllamaFilingEmbeddingGenerator
from app.filings.identity import make_index_version
from app.filings.retrieval import (
    SecFilingRetrievalService,
)
from app.filings.schemas import (
    FilingChunk,
    FilingCorpusManifest,
    FilingCorpusVersion,
    FilingDocument,
    FilingDocumentVersion,
    FilingEvidenceBundle,
    FilingEvidenceExcerpt,
    FilingEvidenceSource,
    FilingRetrievalRequest,
    FilingVectorMatch,
)
from app.infrastructure.db.filing_metadata_repository import SqlFilingMetadataRepository

AS_OF = datetime(2026, 7, 2, tzinfo=UTC)
CIK = "0000000123"
VERSION = FilingDocumentVersion(document_id="doc-1", content_sha256="a" * 64)
EMBEDDING_VERSION = "fake-embedding-v1"
INDEX_VERSION = make_index_version(
    embedding_model_version=EMBEDDING_VERSION,
    parser_version="p1",
    splitter_version="s1",
)
CORPUS = FilingCorpusVersion(corpus_id="corpus-1", index_version=INDEX_VERSION)


def make_request(**changes: Any) -> FilingRetrievalRequest:
    values = {
        "research_id": "research-1",
        "question": "What drives revenue?",
        "asset": "TEST",
        "issuer_cik": CIK,
        "as_of": AS_OF,
        "corpus": CORPUS,
        "top_k": 2,
    }
    values.update(changes)
    return FilingRetrievalRequest.model_validate(values)


def make_document(**changes: Any) -> FilingDocument:
    values = {
        "document_id": VERSION.document_id,
        "content_sha256": VERSION.content_sha256,
        "issuer_cik": CIK,
        "accession_number": "0000000123-26-000001",
        "filename": "report.htm",
        "form": "10-Q",
        "source_url": "https://www.sec.gov/Archives/edgar/data/123/1/report.htm",
        "published_at": AS_OF - timedelta(days=1),
        "report_period_end": date(2026, 6, 30),
        "raw_file_ref": "raw/report.htm",
    }
    values.update(changes)
    return FilingDocument.model_validate(values)


def make_chunk(position: int, text: str | None = None) -> FilingChunk:
    return FilingChunk(
        chunk_id=f"chunk-{position}",
        document=VERSION,
        text=text or f"Revenue passage {position} with reported dollars.",
        section_path=["Note 3. Revenue"],
        position=position,
        source_locator=f"body > table:nth-of-type({position + 1})",
        token_count=7,
        parser_version="p1",
        splitter_version="s1",
    )


class FakeMetadata:
    def __init__(self) -> None:
        self.document = make_document()
        self.chunks = [make_chunk(0), make_chunk(1), make_chunk(2)]
        self.chunk_reads: list[list[str]] = []
        self.corpus_reads: list[str] = []
        self.manifest = FilingCorpusManifest(
            corpus_id=CORPUS.corpus_id,
            asset="TEST",
            issuer_cik=CIK,
            as_of=AS_OF,
            documents=[VERSION],
            index_version=INDEX_VERSION,
            status="ready",
        )

    async def get_ready_manifest(self, corpus_id: str) -> FilingCorpusManifest | None:
        return self.manifest if corpus_id == CORPUS.corpus_id else None

    async def get_document(self, version: FilingDocumentVersion) -> FilingDocument:
        assert version == VERSION
        return self.document

    async def get_processing_versions(self, corpus_id: str) -> tuple[str, str]:
        return ("p1", "s1")

    async def get_chunks(self, chunk_ids: list[str]) -> list[FilingChunk]:
        self.chunk_reads.append(chunk_ids)
        # SQL is allowed to return a different row order; retrieval must restore rank.
        return list(
            reversed([item for item in self.chunks if item.chunk_id in chunk_ids])
        )

    async def get_corpus_chunks(self, corpus_id: str) -> list[FilingChunk]:
        self.corpus_reads.append(corpus_id)
        assert corpus_id == CORPUS.corpus_id
        return self.chunks


class FakeEmbeddings:
    version = EMBEDDING_VERSION

    def __init__(self) -> None:
        self.queries: list[str] = []

    async def embed_query(self, query: str) -> list[float]:
        self.queries.append(query)
        return [1.0, 0.0]


class FakeIndex:
    def __init__(self) -> None:
        self.calls = 0
        self.matches = [
            FilingVectorMatch(chunk_id="chunk-0", distance=0.8),
            FilingVectorMatch(chunk_id="chunk-1", distance=0.1),
        ]

    async def search(
        self, corpus: FilingCorpusManifest, query_vector: list[float], limit: int
    ) -> list[FilingVectorMatch]:
        self.calls += 1
        return self.matches[:limit]


def make_retriever(
    metadata: FakeMetadata | SqlFilingMetadataRepository,
    embeddings: FakeEmbeddings | OllamaFilingEmbeddingGenerator,
    index: FakeIndex | ChromaFilingVectorIndex,
) -> SecFilingRetrievalService:
    return SecFilingRetrievalService(metadata, embeddings, index)


def make_excerpt(rank: int, chunk_id: str, text: str) -> FilingEvidenceExcerpt:
    doc = make_document()
    return FilingEvidenceExcerpt(
        rank=rank,
        chunk_id=chunk_id,
        text=text,
        retrieval_distance=float(rank) / 10,
        source=FilingEvidenceSource(
            document=VERSION,
            accession_number=doc.accession_number,
            filename=doc.filename,
            form=doc.form,
            source_url=doc.source_url,
            published_at=doc.published_at,
            report_period_end=doc.report_period_end,
            section_path=["Note 3. Revenue"],
            source_locator=f"body > table:nth-of-type({rank})",
        ),
    )


def make_bundle(excerpts: list[FilingEvidenceExcerpt]) -> FilingEvidenceBundle:
    return FilingEvidenceBundle(
        request=make_request(),
        parser_version="p1",
        splitter_version="s1",
        embedding_version=EMBEDDING_VERSION,
        excerpts=excerpts,
    )


class FakeChatCounter:
    count_kind: Literal["local_tokenizer"] = "local_tokenizer"
    version = "test-chat-tokenizer-v1"

    def count_text(self, text: str) -> int:
        return len(text)

    def count_prompt(self, prompt: str) -> int:
        return len(prompt) + 4


class QuestionPrompt:
    """A prompt with a fixed instruction, as a feature would supply."""

    version = "question-v1"

    def render(self, formatted_context: str) -> str:
        return f"Answer from the filings: did revenue grow?\n{formatted_context}"
