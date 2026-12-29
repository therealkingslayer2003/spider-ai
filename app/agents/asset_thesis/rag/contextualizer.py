"""Contextual retrieval: say where a passage comes from before indexing it.

A passage such as a bare "Q4 26 Outlook" table names neither its company nor its
topic, so neither meaning-based nor keyword search can find it. Code writes the facts
it already knows (company, form, dates); a local model adds one sentence on what the
passage is about. The result is searched together with the passage but is never filing
evidence, so it stays out of ``FilingChunk.text``.

https://www.anthropic.com/research/contextual-retrieval does this for every passage,
with the whole filing in the prompt. Locally that would take over half an hour per
company, so only exhibit passages without a heading get a context: press releases and
investor letters. In the filings themselves only cover pages lack one. The model sees
the start of the document, the text just before, and a run of neighbouring passages.
"""

import hashlib
import json
import logging
from collections import defaultdict
from collections.abc import Iterator, Sequence

from pydantic import BaseModel, Field

from app.agents.asset_thesis.rag.capabilities import FilingContextStore
from app.domain.schemas.thesis_rag import (
    FilingChunk,
    FilingDocument,
    FilingDocumentVersion,
)
from app.llm.base import BaseChatModelClient
from app.llm.prompts.filing_context_prompts import (
    CONTEXT_PROMPT_VERSION,
    build_context_prompt,
)

logger = logging.getLogger(__name__)
_OPENING_CHARS = 1500
_BEFORE_CHARS = 600


class PassageContext(BaseModel):
    number: int
    context: str = Field(description="One sentence of at most 30 words")


class PassageContexts(BaseModel):
    contexts: list[PassageContext]


class FilingChunkContextualizer:
    """Give each exhibit passage that has no heading a context."""

    def __init__(
        self,
        store: FilingContextStore,
        llm: BaseChatModelClient,
        *,
        model: str,
        group_size: int,
        max_chars: int,
        skip_exhibits: Sequence[str] = (),
    ) -> None:
        if max_chars <= 0 or group_size <= 0:
            raise ValueError("Context limits must be positive")
        self._store = store
        self._llm = llm
        self._group_size = group_size
        self._max_chars = max_chars
        # Exhibits that search leaves out are not worth the model's time.
        self._skip_exhibits = frozenset(skip_exhibits)
        settings = {
            "prompt": CONTEXT_PROMPT_VERSION,
            "model": model,
            "group_size": group_size,
            "max_chars": max_chars,
            "skip": sorted(self._skip_exhibits),
        }
        digest = hashlib.sha256(json.dumps(settings, sort_keys=True).encode())
        self.version = f"sec-context-v1-{digest.hexdigest()[:16]}"

    async def contextualize(
        self,
        asset: str,
        documents: Sequence[FilingDocument],
        chunks: Sequence[FilingChunk],
    ) -> list[FilingChunk]:
        """The same chunks, with ``context`` where a passage needs one."""
        by_document: dict[tuple[str, str], list[FilingChunk]] = defaultdict(list)
        for chunk in chunks:
            by_document[_key(chunk.document)].append(chunk)
        contexts = await self._store.get_contexts(
            [chunk.chunk_id for chunk in chunks if not chunk.section_path],
            self.version,
        )
        for document in documents:
            exhibit = (document.exhibit_type or "").split(".")[0]
            if not exhibit or exhibit in self._skip_exhibits:
                continue
            assert document.content_sha256 is not None
            members = by_document[(document.document_id, document.content_sha256)]
            members.sort(key=lambda chunk: chunk.position)
            await self._write_document(asset, document, members, contexts)
        return [
            chunk.model_copy(update={"context": contexts.get(chunk.chunk_id, "")})
            for chunk in chunks
        ]

    async def _write_document(
        self,
        asset: str,
        document: FilingDocument,
        chunks: Sequence[FilingChunk],
        contexts: dict[str, str],
    ) -> None:
        filing = _filing(asset, document)
        opening = "\n".join(chunk.text for chunk in chunks[:2])[:_OPENING_CHARS]
        for start, group in self._groups(chunks):
            if all(chunk.chunk_id in contexts for chunk in group):
                continue
            before = chunks[start - 1].text[-_BEFORE_CHARS:] if start else ""
            sentences = await self._describe(filing, opening, before, group)
            written = {
                chunk.chunk_id: self._join(filing, sentences.get(number, ""))
                for number, chunk in enumerate(group, 1)
            }
            # Saved group by group, so an interrupted run resumes here.
            await self._store.save_contexts(written, self.version)
            contexts.update(written)

    def _groups(
        self, chunks: Sequence[FilingChunk]
    ) -> Iterator[tuple[int, Sequence[FilingChunk]]]:
        """Runs of neighbouring passages without a heading, at most one group long."""
        start = 0
        while start < len(chunks):
            end = start
            while (
                end < len(chunks)
                and end - start < self._group_size
                and not chunks[end].section_path
            ):
                end += 1
            if end > start:
                yield start, chunks[start:end]
            start = max(end, start + 1)

    async def _describe(
        self, filing: str, opening: str, before: str, group: Sequence[FilingChunk]
    ) -> dict[int, str]:
        """One sentence per passage; a passage the model skips twice gets none."""
        sentences: dict[int, str] = {}
        for _ in range(2):
            missing = [n for n in range(1, len(group) + 1) if n not in sentences]
            if not missing:
                break
            prompt = build_context_prompt(
                filing=filing,
                opening=opening,
                before=before,
                passages=[group[n - 1] for n in missing],
            )
            try:
                reply = await self._llm.generate(
                    prompt, response_schema=PassageContexts
                )
            except Exception:
                logger.warning("thesis_rag.contextualize.failed", exc_info=True)
                continue
            for item in reply.contexts:
                text = " ".join(item.context.split())
                if text and 1 <= item.number <= len(missing):
                    sentences.setdefault(missing[item.number - 1], text)
        if len(sentences) < len(group):
            logger.warning(
                "thesis_rag.contextualize.no_sentence filing=%s chunk_ids=%s",
                filing,
                [
                    chunk.chunk_id
                    for number, chunk in enumerate(group, 1)
                    if number not in sentences
                ],
            )
        return sentences

    def _join(self, filing: str, sentence: str) -> str:
        value = f"{filing}\n{sentence}" if sentence else filing
        if len(value) <= self._max_chars:
            return value
        return value[: self._max_chars].rsplit(" ", 1)[0]


def _key(version: FilingDocumentVersion) -> tuple[str, str]:
    return version.document_id, version.content_sha256


def _filing(asset: str, document: FilingDocument) -> str:
    kind = document.form
    if document.exhibit_type:
        # Results releases and investor letters are filed as exhibit 99.
        release = document.exhibit_type.startswith("EX-99")
        kind += (
            " press release or investor letter" if release else ""
        ) + f" ({document.exhibit_type})"
    period = (
        f", period ended {document.report_period_end}"
        if document.report_period_end and document.form != "8-K"
        else ""
    )
    return f"{asset} {kind} filed {document.published_at.date()}{period}"
