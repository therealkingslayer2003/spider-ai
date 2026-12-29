"""Scoped dense or hybrid search over one verified SEC filing corpus."""

import logging
from collections.abc import Mapping, Sequence
from time import perf_counter

from app.agents.asset_thesis.rag.capabilities import (
    FilingContextStore,
    FilingEmbeddingGenerator,
    FilingMetadataRepository,
    FilingVectorIndex,
)
from app.agents.asset_thesis.rag.identity import make_index_version
from app.agents.asset_thesis.rag.observability import log_failure_once, rag_run
from app.agents.asset_thesis.rag.reranking import (
    FilingCandidateMatch,
    HybridFilingCandidateRanker,
    LexicalFilingReranker,
)
from app.domain.schemas.thesis_rag import (
    FilingChunk,
    FilingDocument,
    FilingEvidenceBundle,
    FilingEvidenceExcerpt,
    FilingEvidenceSource,
    FilingRetrievalRequest,
)

logger = logging.getLogger(__name__)


class NoVectorsFoundError(RuntimeError):
    """A ready filing corpus returned no vectors for a dense search."""


class SecFilingRetrievalService:
    """Return ranked canonical SQL chunks from a selected ready corpus."""

    def __init__(
        self,
        metadata: FilingMetadataRepository,
        embeddings: FilingEmbeddingGenerator,
        vector_index: FilingVectorIndex,
        *,
        reranker: LexicalFilingReranker | None = None,
        candidate_k: int | None = None,
        hybrid_ranker: HybridFilingCandidateRanker | None = None,
        skip_exhibits: Sequence[str] = (),
        contexts: FilingContextStore | None = None,
        context_version: str | None = None,
    ) -> None:
        if (reranker is not None or hybrid_ranker is not None) and (
            candidate_k is None or candidate_k <= 0
        ):
            raise ValueError("A positive candidate limit is required for ranking")
        if (contexts is None) != (context_version is None):
            raise ValueError("Passage contexts need both a store and a version")
        self._metadata = metadata
        self._contexts = contexts
        self._context_version = context_version
        self._embeddings = embeddings
        self._vector_index = vector_index
        self._reranker = reranker
        self._candidate_k = candidate_k
        self._hybrid_ranker = hybrid_ranker
        # "EX-1" skips EX-1 and EX-1.1, not EX-10.
        self._skip_exhibits = frozenset(skip_exhibits)

    @property
    def ranking_version(self) -> str:
        versions = [
            item.version
            for item in (self._hybrid_ranker, self._reranker)
            if item is not None
        ]
        if not versions:
            versions = ["dense-v1"]
        if self._skip_exhibits:
            versions.append("skip-" + ",".join(sorted(self._skip_exhibits)))
        return "+".join(versions)

    async def retrieve(self, request: FilingRetrievalRequest) -> FilingEvidenceBundle:
        result, _ = await self.retrieve_with_candidates(request)
        return result

    async def retrieve_with_candidates(
        self, request: FilingRetrievalRequest
    ) -> tuple[FilingEvidenceBundle, list[FilingEvidenceExcerpt]]:
        """Expose the candidate order for diagnostics without repeating search."""
        with rag_run(request.research_id) as run_id:
            started = perf_counter()
            logger.info(
                "thesis_rag.retrieve.start run_id=%s corpus_id=%s top_k=%d",
                run_id,
                request.corpus.corpus_id,
                request.top_k,
            )
            try:
                result, candidates = await self._retrieve(request)
            except Exception:
                log_failure_once(
                    logger,
                    "retrieve",
                    ids=f"corpus_id={request.corpus.corpus_id}",
                )
                raise
            logger.info(
                "thesis_rag.retrieve.done run_id=%s corpus_id=%s "
                "matches=%d embedding_version=%s duration_ms=%.1f",
                run_id,
                request.corpus.corpus_id,
                len(result.excerpts),
                result.embedding_version,
                (perf_counter() - started) * 1000,
            )
            if logger.isEnabledFor(logging.DEBUG):
                logger.debug(
                    "thesis_rag.retrieve.matches run_id=%s question=%r "
                    "chunk_distances=%s",
                    run_id,
                    request.question,
                    [
                        (item.chunk_id, item.retrieval_distance)
                        for item in result.excerpts
                    ],
                )
            return result, candidates

    async def _retrieve(
        self, request: FilingRetrievalRequest
    ) -> tuple[FilingEvidenceBundle, list[FilingEvidenceExcerpt]]:
        manifest = await self._metadata.get_ready_manifest(request.corpus.corpus_id)
        if manifest is None:
            raise ValueError("Filing corpus is missing or not ready")
        if (
            manifest.index_version != request.corpus.index_version
            or manifest.asset.upper() != request.asset.upper()
            or manifest.issuer_cik != request.issuer_cik
        ):
            raise ValueError("Filing corpus does not match the research selection")
        # Corpora are shared across runs; one is usable only when all of its
        # content was published by this run's as_of.
        if manifest.as_of > request.as_of:
            raise ValueError("Filing corpus was published after the research as_of")
        documents: dict[tuple[str, str], FilingDocument] = {}
        for version in manifest.documents:
            document = await self._metadata.get_document(version)
            if document is None or document.published_at > request.as_of:
                raise RuntimeError("Ready corpus has a missing or future document")
            documents[(version.document_id, version.content_sha256)] = document

        processing = await self._metadata.get_processing_versions(manifest.corpus_id)
        if processing is None:
            raise RuntimeError("Ready corpus has no chunk processing version")
        expected_index = make_index_version(
            embedding_model_version=self._embeddings.version,
            parser_version=processing[0],
            splitter_version=processing[1],
            context_version=self._context_version,
        )
        if expected_index != manifest.index_version:
            raise ValueError(
                "Query embedding or context settings differ from the indexed corpus"
            )
        query_vector = await self._embeddings.embed_query(request.question)
        candidate_limit = (
            max(request.top_k, self._candidate_k)
            if (self._reranker is not None or self._hybrid_ranker is not None)
            and self._candidate_k is not None
            else request.top_k
        )
        skipped = await self._skipped_chunks(manifest.corpus_id, documents)
        matches = [
            item
            for item in await self._vector_index.search(
                manifest, query_vector, candidate_limit + len(skipped)
            )
            if item.chunk_id not in skipped
        ]
        if not matches:
            raise NoVectorsFoundError("Ready corpus search returned no vectors")
        dense = sorted(matches, key=lambda item: item.distance)[:candidate_limit]
        if self._hybrid_ranker is not None:
            canonical = await self._with_contexts(
                await self._metadata.get_corpus_chunks(manifest.corpus_id)
            )
            by_id = {
                item.chunk_id: item
                for item in canonical
                if item.chunk_id not in skipped
            }
            candidates = self._hybrid_ranker.rank(
                request.question, dense, by_id, candidate_limit
            )
        else:
            canonical = await self._with_contexts(
                await self._metadata.get_chunks([item.chunk_id for item in dense])
            )
            by_id = {item.chunk_id: item for item in canonical}
            candidates = [
                FilingCandidateMatch(chunk_id=item.chunk_id, distance=item.distance)
                for item in dense
            ]
        ranked = (
            self._reranker.rerank(request.question, candidates, by_id)
            if self._reranker is not None
            else candidates
        )
        if self._hybrid_ranker is not None:
            candidate_by_id = {item.chunk_id: item for item in candidates}
            ranked = self._hybrid_ranker.diversify_final(
                request.question,
                [candidate_by_id[item.chunk_id] for item in ranked],
                candidates,
                by_id,
            )
        ordered = ranked[: request.top_k]
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "thesis_rag.retrieve.ranking corpus_id=%s dense=%s "
                "candidates=%s final=%s",
                manifest.corpus_id,
                [(item.chunk_id, item.distance) for item in dense],
                [item.chunk_id for item in candidates],
                [item.chunk_id for item in ordered],
            )

        def excerpts_for(ranked):
            excerpts = []
            for rank, match in enumerate(ranked, start=1):
                chunk = by_id[match.chunk_id]
                document = documents[
                    (chunk.document.document_id, chunk.document.content_sha256)
                ]
                excerpts.append(
                    FilingEvidenceExcerpt(
                        rank=rank,
                        chunk_id=chunk.chunk_id,
                        text=chunk.text,
                        context=chunk.context,
                        retrieval_distance=match.distance,
                        source=FilingEvidenceSource(
                            document=chunk.document,
                            accession_number=document.accession_number,
                            filename=document.filename,
                            form=document.form,
                            exhibit_type=document.exhibit_type,
                            source_url=document.source_url,
                            published_at=document.published_at,
                            report_period_end=document.report_period_end,
                            section_path=chunk.section_path,
                            source_locator=chunk.source_locator,
                        ),
                    )
                )
            return excerpts

        return FilingEvidenceBundle(
            request=request,
            parser_version=processing[0],
            splitter_version=processing[1],
            embedding_version=self._embeddings.version,
            ranking_version=self.ranking_version,
            excerpts=excerpts_for(ordered),
        ), excerpts_for(candidates)

    async def _with_contexts(self, chunks: list[FilingChunk]) -> list[FilingChunk]:
        if self._contexts is None or self._context_version is None:
            return chunks
        contexts = await self._contexts.get_contexts(
            [chunk.chunk_id for chunk in chunks], self._context_version
        )
        return [
            chunk.model_copy(update={"context": contexts.get(chunk.chunk_id, "")})
            for chunk in chunks
        ]

    async def _skipped_chunks(
        self, corpus_id: str, documents: Mapping[tuple[str, str], FilingDocument]
    ) -> set[str]:
        """Chunks of legal exhibits, unless the corpus holds nothing else."""
        skipped = {
            key
            for key, document in documents.items()
            if (document.exhibit_type or "").split(".")[0] in self._skip_exhibits
        }
        if not skipped or len(skipped) == len(documents):
            return set()
        return {
            chunk.chunk_id
            for chunk in await self._metadata.get_corpus_chunks(corpus_id)
            if (chunk.document.document_id, chunk.document.content_sha256) in skipped
        }
