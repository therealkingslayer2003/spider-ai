"""Shared retrieval for Thesis sections (T1, T3, T4).

Each section asks a fixed set of questions, interleaves the results by rank,
and completes lead-in excerpts: a short chunk ending with a colon ("... were as
follows:") is followed by the table or list it introduces, which usually lacks
the words that made the lead-in match.
"""

from datetime import datetime

from app.agents.asset_thesis.rag.capabilities import FilingMetadataRepository
from app.agents.asset_thesis.rag.retrieval import SecFilingRetrievalService
from app.core.exceptions import ServiceError
from app.domain.schemas.thesis_data import PreparedFilingCorpus
from app.domain.schemas.thesis_rag import (
    FilingChunk,
    FilingCorpusVersion,
    FilingEvidenceBundle,
    FilingEvidenceExcerpt,
    FilingRetrievalRequest,
)

_LEAD_IN_MAX_CHARS = 400


class SectionRetriever:
    def __init__(
        self,
        retrieval: SecFilingRetrievalService,
        metadata: FilingMetadataRepository,
        *,
        top_k: int,
    ) -> None:
        if top_k <= 0:
            raise ValueError("Section retrieval needs a positive top_k.")
        self._retrieval = retrieval
        self._metadata = metadata
        self._top_k = top_k

    async def retrieve(
        self,
        *,
        questions: tuple[str, ...],
        asset: str,
        research_id: str,
        as_of: datetime,
        corpus: PreparedFilingCorpus,
    ) -> FilingEvidenceBundle:
        bundles = [
            await self._retrieval.retrieve(
                FilingRetrievalRequest(
                    research_id=research_id,
                    question=question,
                    asset=asset,
                    issuer_cik=corpus.issuer_cik,
                    as_of=as_of,
                    corpus=FilingCorpusVersion(
                        corpus_id=corpus.corpus_id,
                        index_version=corpus.index_version,
                    ),
                    top_k=self._top_k,
                )
            )
            for question in questions
        ]
        merged = merge_bundles(bundles)
        chunks = await self._metadata.get_corpus_chunks(corpus.corpus_id)
        return complete_lead_ins(merged, chunks)


def merge_bundles(bundles: list[FilingEvidenceBundle]) -> FilingEvidenceBundle:
    """Interleave per-question results by rank so each question contributes early."""
    first = bundles[0]
    versions = {
        (b.parser_version, b.splitter_version, b.embedding_version) for b in bundles
    }
    if len(versions) != 1:
        raise ServiceError("Section retrieval mixed index versions.")
    ordered = sorted(
        (
            (excerpt.rank, index, excerpt)
            for index, bundle in enumerate(bundles)
            for excerpt in bundle.excerpts
        ),
        key=lambda item: (item[0], item[1]),
    )
    seen: set[str] = set()
    merged: list[FilingEvidenceExcerpt] = []
    for _, _, excerpt in ordered:
        if excerpt.chunk_id not in seen:
            seen.add(excerpt.chunk_id)
            merged.append(excerpt)
    return _with_excerpts(first, merged, [b.request.question for b in bundles])


def complete_lead_ins(
    bundle: FilingEvidenceBundle, chunks: list[FilingChunk]
) -> FilingEvidenceBundle:
    """Insert the chunk that follows each lead-in, right after it."""
    by_position = {
        (
            chunk.document.document_id,
            chunk.document.content_sha256,
            chunk.position,
        ): chunk
        for chunk in chunks
    }
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    present = {excerpt.chunk_id for excerpt in bundle.excerpts}
    completed: list[FilingEvidenceExcerpt] = []
    for excerpt in bundle.excerpts:
        completed.append(excerpt)
        text = excerpt.text.strip()
        if not text.endswith(":") or len(text) > _LEAD_IN_MAX_CHARS:
            continue
        current = by_id.get(excerpt.chunk_id)
        if current is None:
            continue
        follower = by_position.get(
            (
                current.document.document_id,
                current.document.content_sha256,
                current.position + 1,
            )
        )
        if follower is None or follower.chunk_id in present:
            continue
        present.add(follower.chunk_id)
        completed.append(
            excerpt.model_copy(
                update={
                    "chunk_id": follower.chunk_id,
                    "text": follower.text,
                    "retrieval_distance": None,
                    "source": excerpt.source.model_copy(
                        update={
                            "section_path": follower.section_path,
                            "source_locator": follower.source_locator,
                        }
                    ),
                }
            )
        )
    return _with_excerpts(bundle, completed, [bundle.request.question])


def _with_excerpts(
    bundle: FilingEvidenceBundle,
    excerpts: list[FilingEvidenceExcerpt],
    questions: list[str],
) -> FilingEvidenceBundle:
    ranked = [
        excerpt.model_copy(update={"rank": index})
        for index, excerpt in enumerate(excerpts, 1)
    ]
    request = bundle.request.model_copy(
        update={"question": " | ".join(questions), "top_k": len(ranked)}
    )
    return bundle.model_copy(update={"request": request, "excerpts": ranked})
