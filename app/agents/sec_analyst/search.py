"""Search filings with the investor's question and filing-style versions of it.

The steps are fixed: reword once, search every wording, merge by rank, then let a
small local model that reads question and passage together order the best candidates.
The chat model only proposes words to search for; it never decides what to do next.
The question's own best passages always stay candidates, so a bad rewording cannot
push them out. An opinion question has no such passage, so it also searches a fixed list
of topics, each keeping its own best passages (``topics.py``). Last, the passages get
back what splitting a filing took from them: the table a paragraph discusses, the unit
of a table and the heading of each number.
"""

import asyncio
import logging
import re
from collections.abc import Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, Field, create_model

from app.agents.asset_thesis.rag.capabilities import FilingMetadataRepository
from app.agents.asset_thesis.rag.retrieval import SecFilingRetrievalService
from app.agents.asset_thesis.rag.table_labels import FilingTableLabeller
from app.agents.sec_analyst.passage_filter import (
    PASSAGE_FILTER_VERSION,
    says_nothing,
    title_text,
    with_content,
    without_copies,
)
from app.agents.sec_analyst.topics import (
    FIGURE_TOPICS,
    OPINION_TOPICS,
    TOPICS_VERSION,
    best_per_topic,
)
from app.agents.sec_analyst.units import stated_units, table_units
from app.domain.schemas.thesis_rag import (
    FilingChunk,
    FilingEvidenceBundle,
    FilingEvidenceExcerpt,
    FilingRetrievalRequest,
)
from app.llm.base import BaseChatModelClient
from app.llm.prompts.sec_analyst_prompts import (
    build_forecast_subject_prompt,
    build_kind_prompt,
    build_reword_prompt,
)

logger = logging.getLogger(__name__)
_RRF_K = 60
_TITLE_REACH = 4
_FORM = (
    r"(?:(?:form\s+)?(?:10-?K|10-?Q|8-?K)(?:/A)?(?:\s+(?:filing|report)s?)?"
    r"|(?:annual|quarterly|current|SEC)\s+(?:report|filing)s?|filings?)"
)
# "customers listed in the 10-K filing" also finds cover pages and exhibit lists.
_IN_THE_FILING = re.compile(
    r"\s*\b(?:(?:identified|listed|disclosed|mentioned|reported|described|included|"
    r"stated|found|presented|noted)\s+)?(?:in|from|within)\s+(?:the|this|its|an?)\s+"
    rf"(?:latest\s+|recent\s+|\d{{4}}\s+)?{_FORM}\b",
    re.IGNORECASE,
)


def without_filing_name(phrase: str) -> str:
    """ "customers listed in the 10-K filing" becomes "customers"."""
    phrase = " ".join(phrase.split())
    return _IN_THE_FILING.sub("", phrase).strip() or phrase


class SearchPhrases(BaseModel):
    phrases: list[str] = Field(description="Search phrases in filing language")


class QuestionKind(BaseModel):
    kind: Literal[
        "amount",
        "date",
        "reason",
        "consequence",
        "event",
        "change",
        "forecast",
        "opinion",
    ]


class ForecastSubject(BaseModel):
    subject: Literal[
        "sales", "money", "deal", "law", "product", "payout", "stock_price"
    ]


def phrases_schema(count: int) -> type[SearchPhrases]:
    """Exactly ``count`` phrases: without it small models stop early or never reply."""
    return create_model(
        "SearchPhrases",
        __base__=SearchPhrases,
        phrases=(
            list[str],
            Field(
                description="Different search phrases in filing language",
                min_length=count,
                max_length=count,
            ),
        ),
    )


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
        opinion_question_passages: int,
        reranker: PassageReranker | None = None,
        rerank_candidates: int = 0,
        rerank_weight: float = 1,
        table_labeller: FilingTableLabeller | None = None,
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
        self._opinion_question_passages = opinion_question_passages
        self._reranker = reranker
        self._rerank_candidates = rerank_candidates
        self._rerank_weight = rerank_weight
        self._table_labeller = table_labeller

    @property
    def version(self) -> str:
        version = f"{self._retrieval.ranking_version}+{PASSAGE_FILTER_VERSION}"
        if self._reranker is not None:
            version += (
                f"+rerank-{self._reranker.version}-c{self._rerank_candidates}"
                f"-w{self._rerank_weight!r}"
            )
        return version

    async def search(self, request: FilingRetrievalRequest) -> FilingEvidenceBundle:
        kind = await self.kind(request)
        judgement = kind == "opinion"
        request = request.model_copy(
            update={
                "judgement": judgement,
                "share_price_forecast": kind == "forecast"
                and await self._about_share_price(request),
            }
        )
        if request.share_price_forecast:
            # It is declined whatever is found.
            return await self._retrieval.retrieve(request)
        phrases = await self.reword(request)
        bundle = await self.search_wordings(request, phrases)
        if judgement:
            bundle = await self.with_topics(bundle)
        return await self.complete(bundle)

    async def with_topics(self, bundle: FilingEvidenceBundle) -> FilingEvidenceBundle:
        """The topics' passages first, then the best few of the question's own search.

        They are not ranked by the question: "biggest danger" ranks legal notices and
        general risk language above any figure."""
        request = bundle.request
        results = await asyncio.gather(
            *(
                self._retrieval.retrieve(
                    request.model_copy(
                        update={"question": topic, "top_k": self._phrase_top_k}
                    )
                )
                for topic in OPINION_TOPICS
            )
        )
        ranked = [with_content(item.excerpts) for item in results]
        figures = len(FIGURE_TOPICS)
        found = best_per_topic(ranked[:figures], ranked[figures:])
        own = bundle.excerpts[: self._opinion_question_passages]
        unique = {item.chunk_id: item for item in (*found, *own)}
        return bundle.model_copy(
            update={
                "ranking_version": f"{bundle.ranking_version}+{TOPICS_VERSION}",
                "excerpts": _ranked(without_copies(list(unique.values()))),
            }
        )

    async def complete(self, bundle: FilingEvidenceBundle) -> FilingEvidenceBundle:
        """Give the found passages what the split of a filing took from them."""
        chunks = await self._metadata.get_corpus_chunks(bundle.request.corpus.corpus_id)
        excerpts = with_tables_above(bundle.excerpts, chunks)
        excerpts = with_table_units(with_table_titles(excerpts, chunks), chunks)
        if self._table_labeller is not None:
            excerpts = await self._table_labeller.label(excerpts)
        return bundle.model_copy(update={"excerpts": excerpts})

    async def kind(self, request: FilingRetrievalRequest) -> str | None:
        """What would answer the question; None, an ordinary one, on failure."""
        if not self._phrases:
            return None
        try:
            reply = await self._llm.generate(
                build_kind_prompt(request.question), response_schema=QuestionKind
            )
        except Exception:
            logger.warning("sec_analyst.kind.failed", exc_info=True)
            return None
        return reply.kind

    async def _about_share_price(self, request: FilingRetrievalRequest) -> bool:
        try:
            reply = await self._llm.generate(
                build_forecast_subject_prompt(request.question),
                response_schema=ForecastSubject,
            )
        except Exception:
            logger.warning("sec_analyst.forecast_subject.failed", exc_info=True)
            return False
        return reply.subject == "stock_price"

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
            judgement=request.judgement,
        )
        try:
            reply = await self._llm.generate(
                prompt, response_schema=phrases_schema(self._phrases)
            )
        except Exception:
            logger.warning("sec_analyst.reword.failed", exc_info=True)
            return []
        cleaned = (without_filing_name(phrase) for phrase in reply.phrases)
        return list(dict.fromkeys(p for p in cleaned if p))[: self._phrases]

    async def search_wordings(
        self, request: FilingRetrievalRequest, phrases: Sequence[str]
    ) -> FilingEvidenceBundle:
        depth = max(request.top_k, self._rerank_candidates, self._phrase_top_k)
        limit = max(request.top_k, self._rerank_candidates) if self._reranker else depth
        bundles = await asyncio.gather(
            *(
                self._retrieval.retrieve(
                    request.model_copy(update={"question": wording, "top_k": depth})
                )
                for wording in (request.question, *phrases)
            )
        )
        merged = merge_by_rank(
            [_ranked(with_content(bundle.excerpts)) for bundle in bundles],
            weights=[self._question_weight, *(1.0 for _ in phrases)],
            keep=self._question_slots,
            limit=limit,
        )
        ordered = _ranked(without_copies(await self._rerank(request, merged)))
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


def with_table_units(
    excerpts: Sequence[FilingEvidenceExcerpt], chunks: Sequence[FilingChunk]
) -> list[FilingEvidenceExcerpt]:
    """Name the unit for tables that do not state it: their title's, or the filing's."""
    units = table_units(chunks)
    result = []
    for item in excerpts:
        unit = ""
        if "|" in item.text and not stated_units(item.text):
            in_title = stated_units(item.table_title)
            unit = (
                in_title[-1]
                if in_title
                else units.get(item.source.document.document_id, "")
            )
        result.append(item.model_copy(update={"table_unit": unit}))
    return result


def with_table_titles(
    excerpts: Sequence[FilingEvidenceExcerpt], chunks: Sequence[FilingChunk]
) -> list[FilingEvidenceExcerpt]:
    """Put back the title that splitting left in the passage before the table."""
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    by_place = {(chunk.document.document_id, chunk.position): chunk for chunk in chunks}
    return [
        item.model_copy(update={"table_title": _title(chunk, by_place)})
        if _is_table(item.text) and (chunk := by_id.get(item.chunk_id))
        else item
        for item in excerpts
    ]


def _title(chunk: FilingChunk, by_place: dict[tuple[str, int], FilingChunk]) -> str:
    heading = chunk.text.split("\n", 1)[0]
    for position in range(chunk.position - 1, chunk.position - _TITLE_REACH - 1, -1):
        above = by_place.get((chunk.document.document_id, position))
        if above is None or above.section_path != chunk.section_path:
            return ""
        if says_nothing(above.text):
            if title := title_text(above.text):
                return title
        elif not _is_table(above.text) or above.text.split("\n", 1)[0] != heading:
            # Only an earlier part of the same long table may stand in between.
            return ""
    return ""


def _ranked(excerpts: Sequence[FilingEvidenceExcerpt]) -> list[FilingEvidenceExcerpt]:
    return [
        item.model_copy(update={"rank": rank}) for rank, item in enumerate(excerpts, 1)
    ]


def _is_table(text: str) -> bool:
    return text.count(" | ") > 3


def with_tables_above(
    excerpts: Sequence[FilingEvidenceExcerpt], chunks: Sequence[FilingChunk]
) -> list[FilingEvidenceExcerpt]:
    """Put the table a paragraph discusses in front of it.

    Below a table a filing often explains only the changes ("increased by $513
    million"). Search finds that paragraph by its words and misses the table with the
    totals, and the change is then easily taken for the total.
    """
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    by_place = {(chunk.document.document_id, chunk.position): chunk for chunk in chunks}
    present = {item.chunk_id for item in excerpts}
    result: list[FilingEvidenceExcerpt] = []
    for item in excerpts:
        chunk = by_id.get(item.chunk_id)
        above = chunk and by_place.get((chunk.document.document_id, chunk.position - 1))
        if (
            chunk
            and above
            and not _is_table(chunk.text)
            and _is_table(above.text)
            and above.section_path == chunk.section_path
            and above.chunk_id not in present
        ):
            present.add(above.chunk_id)
            source = item.source.model_copy(
                update={"source_locator": above.source_locator}
            )
            result.append(
                FilingEvidenceExcerpt(
                    rank=item.rank,
                    chunk_id=above.chunk_id,
                    text=above.text,
                    context=above.context,
                    source=source,
                )
            )
        result.append(item)
    return _ranked(result)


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
