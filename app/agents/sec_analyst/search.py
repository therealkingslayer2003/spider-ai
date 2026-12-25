"""Search filings with the investor's question and filing-style versions of it.

The steps are fixed: reword once, search every wording, merge by rank, then let a
small local model that reads question and passage together order the best candidates.
The chat model only proposes words to search for; it never decides what to do next.
The question's own best passages always stay candidates, so a bad rewording cannot
push them out.
"""

import asyncio
import logging
from collections.abc import Sequence
from typing import Protocol

from pydantic import BaseModel, Field

from app.agents.asset_thesis.rag.capabilities import FilingMetadataRepository
from app.agents.asset_thesis.rag.retrieval import SecFilingRetrievalService
from app.agents.sec_analyst.units import stated_units, table_units
from app.domain.schemas.thesis_rag import (
    FilingEvidenceBundle,
    FilingEvidenceExcerpt,
    FilingRetrievalRequest,
)
from app.llm.base import BaseChatModelClient
from app.llm.prompts.sec_analyst_prompts import build_reword_prompt

logger = logging.getLogger(__name__)
_RRF_K = 60


class SearchPhrases(BaseModel):
    phrases: list[str] = Field(description="Search phrases in filing language")


class PassageReranker(Protocol):
    @property
    def version(self) -> str: ...

    async def score(self, question: str, passages: Sequence[str]) -> list[float]: ...


class SecAnalystSearch:
    def __init__(
        self,
        retrieval: SecFilingRetrievalService,
        metadata: FilingMetadataRepository,
        llm: BaseChatModelClient,
        *,
        phrases: int,
        phrase_top_k: int,
        question_weight: float,
        question_slots: int,
        reranker: PassageReranker | None = None,
        rerank_candidates: int = 0,
        rerank_weight: float = 1,
    ) -> None:
        if reranker is not None and rerank_candidates <= 0:
            raise ValueError("Reranking needs a positive candidate limit")
        if not 0 <= rerank_weight <= 1:
            raise ValueError("The reranking weight must be between zero and one")
        self._retrieval = retrieval
        self._metadata = metadata
        self._llm = llm
        self._phrases = phrases
        self._phrase_top_k = phrase_top_k
        self._question_weight = question_weight
        self._question_slots = question_slots
        self._reranker = reranker
        self._rerank_candidates = rerank_candidates
        self._rerank_weight = rerank_weight

    @property
    def version(self) -> str:
        version = self._retrieval.ranking_version
        if self._reranker is not None:
            version += (
                f"+rerank-{self._reranker.version}-c{self._rerank_candidates}"
                f"-w{self._rerank_weight!r}"
            )
        return version

    async def search(self, request: FilingRetrievalRequest) -> FilingEvidenceBundle:
        phrases = await self.reword(request)
        bundle = await self.search_wordings(request, phrases)
        return await self.with_table_units(bundle)

    async def with_table_units(
        self, bundle: FilingEvidenceBundle
    ) -> FilingEvidenceBundle:
        """Name the unit for tables whose heading ended up in another passage."""
        units = table_units(
            await self._metadata.get_corpus_chunks(bundle.request.corpus.corpus_id)
        )
        excerpts = [
            item.model_copy(
                update={
                    "table_unit": units.get(item.source.document.document_id, "")
                    if "|" in item.text and not stated_units(item.text)
                    else ""
                }
            )
            for item in bundle.excerpts
        ]
        return bundle.model_copy(update={"excerpts": excerpts})

    async def reword(self, request: FilingRetrievalRequest) -> list[str]:
        """Filing-style phrases, or none when the model fails."""
        if not self._phrases:
            return []
        manifest = await self._metadata.get_ready_manifest(request.corpus.corpus_id)
        if manifest is None:
            raise ValueError("Filing corpus is missing or not ready")
        documents = [
            document
            for version in manifest.documents
            if (document := await self._metadata.get_document(version)) is not None
        ]
        prompt = build_reword_prompt(
            question=request.question,
            asset=request.asset,
            today=request.as_of.date(),
            documents=documents,
            count=self._phrases,
        )
        try:
            reply = await self._llm.generate(prompt, response_schema=SearchPhrases)
        except Exception:
            logger.warning("sec_analyst.reword.failed", exc_info=True)
            return []
        cleaned = (" ".join(phrase.split()) for phrase in reply.phrases)
        return list(dict.fromkeys(p for p in cleaned if p))[: self._phrases]

    async def search_wordings(
        self, request: FilingRetrievalRequest, phrases: Sequence[str]
    ) -> FilingEvidenceBundle:
        if not phrases and self._reranker is None:
            return await self._retrieval.retrieve(request)
        limit = max(request.top_k, self._rerank_candidates if self._reranker else 0)
        depth = max(limit, self._phrase_top_k)
        bundles = await asyncio.gather(
            *(
                self._retrieval.retrieve(
                    request.model_copy(update={"question": wording, "top_k": depth})
                )
                for wording in (request.question, *phrases)
            )
        )
        merged = merge_by_rank(
            [bundle.excerpts for bundle in bundles],
            weights=[self._question_weight, *(1.0 for _ in phrases)],
            keep=self._question_slots,
            limit=limit,
        )
        ordered = await self._rerank(request, merged)
        return bundles[0].model_copy(
            update={
                "request": request,
                "ranking_version": self.version,
                "excerpts": ordered[: request.top_k],
            }
        )

    async def _rerank(
        self, request: FilingRetrievalRequest, excerpts: list[FilingEvidenceExcerpt]
    ) -> list[FilingEvidenceExcerpt]:
        """Order by the user's own question; keep the merged order on failure."""
        if self._reranker is None:
            return excerpts
        try:
            scores = await self._reranker.score(
                request.question, [_passage(request.asset, item) for item in excerpts]
            )
        except Exception:
            logger.warning("sec_analyst.rerank.failed", exc_info=True)
            return excerpts
        by_score = sorted(range(len(excerpts)), key=lambda i: -scores[i])
        combined = [
            (1 - self._rerank_weight) / (_RRF_K + item.rank) for item in excerpts
        ]
        for rank, index in enumerate(by_score, 1):
            combined[index] += self._rerank_weight / (_RRF_K + rank)
        best = sorted(range(len(excerpts)), key=lambda i: -combined[i])
        return [
            excerpts[index].model_copy(update={"rank": rank})
            for rank, index in enumerate(best, 1)
        ]


def _passage(asset: str, item: FilingEvidenceExcerpt) -> str:
    source = item.source
    heading = item.context or (
        f"{asset} {source.form} filed {source.published_at.date()}. "
        + " > ".join(source.section_path)
    )
    return f"{heading}\n{item.text}"


def merge_by_rank(
    results: Sequence[Sequence[FilingEvidenceExcerpt]],
    *,
    weights: Sequence[float],
    keep: int,
    limit: int,
) -> list[FilingEvidenceExcerpt]:
    """The first result's top ``keep``, then passages several wordings agree on."""
    scores: dict[str, float] = {}
    excerpts: dict[str, FilingEvidenceExcerpt] = {}
    for result, weight in zip(results, weights, strict=True):
        for excerpt in result:
            excerpts.setdefault(excerpt.chunk_id, excerpt)
            scores[excerpt.chunk_id] = scores.get(excerpt.chunk_id, 0) + weight / (
                _RRF_K + excerpt.rank
            )
    kept = [excerpt.chunk_id for excerpt in results[0][:keep]]
    by_score = sorted(scores, key=lambda chunk_id: -scores[chunk_id])
    best = list(dict.fromkeys([*kept, *by_score]))[:limit]
    return [
        excerpts[chunk_id].model_copy(update={"rank": rank})
        for rank, chunk_id in enumerate(best, 1)
    ]
