"""Links that open a filing at the cited passage, not at its first page.

A browser jumps to a phrase named in the link itself ("#:~:text=") and highlights it.
It takes the first match, so the phrase should stand in the filing once; the stored
filing tells. Without a phrase to name, the link opens the whole document as before.
"""

import asyncio
import logging
import re
from collections.abc import Iterable, Iterator, Sequence
from urllib.parse import quote

from app.agents.asset_thesis.rag.capabilities import (
    FilingHtmlParser,
    FilingMetadataRepository,
    RawFilingStore,
)
from app.agents.sec_analyst.checks import unsupported_figures
from app.domain.schemas.sec_analyst import AnswerSource, SecAnswer
from app.domain.schemas.thesis_rag import (
    FilingDocumentVersion,
    FilingEvidenceBundle,
    ParsedFilingDocument,
)

logger = logging.getLogger(__name__)

_CELL = " | "
_SENTENCE = re.compile(r"(?<=[a-z)%\d][.;])\s+(?=[A-Z])")
# A list mark is often an element of its own, which no phrase may reach across.
_LIST_MARK = re.compile(r"^\W+(?=\w)")
_WORD = re.compile(r"[a-z]{3,}")
_SHORTEST_PHRASE = 5
_LONGEST_PHRASE = 16
# A shorter number, "39.3", is too likely to stand in a place the parser does not see.
_SHORTEST_NUMBER = 5


class PassageLinker:
    def __init__(
        self,
        raw_store: RawFilingStore,
        metadata: FilingMetadataRepository,
        parser: FilingHtmlParser,
    ) -> None:
        self._raw_store = raw_store
        self._metadata = metadata
        self._parser = parser

    async def link(self, answer: SecAnswer, bundle: FilingEvidenceBundle) -> SecAnswer:
        """The answer with each source's link pointing at its passage if it can."""
        versions = {
            (str(item.source.source_url), item.text): item.source.document
            for item in bundle.excerpts
        }
        cited = {
            version.content_sha256: version
            for source in answer.sources
            if (version := versions.get((source.url, source.excerpt))) is not None
        }
        pages = dict(
            zip(
                cited,
                await asyncio.gather(*map(self._pieces, cited.values())),
                strict=True,
            )
        )
        sources = []
        for source in answer.sources:
            version = versions.get((source.url, source.excerpt))
            pieces = pages[version.content_sha256] if version else []
            facts = [f.text for f in answer.facts if source.number in f.sources]
            sources.append(_linked(source, facts, pieces))
        return answer.model_copy(update={"sources": sources})

    async def _pieces(self, version: FilingDocumentVersion) -> list[str]:
        try:
            document = await self._metadata.get_document(version)
            if document is None:
                raise ValueError("The filing is not stored")
            parsed = await self._parser.parse(
                document, await self._raw_store.read(version)
            )
        except Exception:
            logger.warning(
                "sec_analyst.links.failed document_id=%s",
                version.document_id,
                exc_info=True,
            )
            return []
        return page_pieces(parsed)


def page_pieces(document: ParsedFilingDocument) -> list[str]:
    """The filing as a browser searches it: a phrase never spans two paragraphs or
    table cells."""
    pieces: list[str] = []
    for block in document.blocks:
        if block.table_rows:
            pieces += [c.text for row in block.table_rows for c in row.cells if c.text]
        else:
            pieces.append(block.text)
    return [piece.lower() for piece in pieces]


def _linked(
    source: AnswerSource, facts: Sequence[str], pieces: Sequence[str]
) -> AnswerSource:
    if not pieces or "#" in source.url:
        return source
    target = passage_target(source.excerpt, facts, pieces)
    if target is None:
        return source
    return source.model_copy(update={"url": f"{source.url}#:~:text={target}"})


def passage_target(
    excerpt: str, facts: Sequence[str], pieces: Sequence[str]
) -> str | None:
    """The phrase nearest to what the facts say that stands in the filing once."""
    places = [
        place
        for line in excerpt.splitlines()
        for place in ([line] if _CELL in line else _SENTENCE.split(line))
        if place.strip()
    ]
    if not places:
        return None
    best = max(range(len(places)), key=lambda i: (_says(places[i], facts), -i))
    for index in sorted(range(len(places)), key=lambda i: abs(i - best)):
        if target := next(_targets(places[index].strip(), pieces), None):
            return target
    # Filings repeat whole sentences; the first copy says the same.
    words = _LIST_MARK.sub("", places[best]).split()
    phrase = " ".join(words[:_LONGEST_PHRASE])
    if len(words) >= _LONGEST_PHRASE and _CELL not in phrase and _count(phrase, pieces):
        return _encoded(phrase)
    return None


def _says(place: str, facts: Sequence[str]) -> tuple[int, int]:
    """How much of one fact the place holds: figures first, then words."""
    return max(
        (
            (
                len(unsupported_figures(fact, []))
                - len(unsupported_figures(fact, [place])),
                len(_words(fact) & _words(place)),
            )
            for fact in facts
        ),
        default=(0, 0),
    )


def _targets(place: str, pieces: Sequence[str]) -> Iterator[str]:
    if _CELL not in place:
        words = _LIST_MARK.sub("", place).split()
        for length in range(_SHORTEST_PHRASE, _LONGEST_PHRASE + 1):
            phrase = " ".join(words[:length])
            if _count(phrase, pieces) == 1:
                yield _encoded(phrase)
            if length >= len(words):
                return
        return
    cells = [cell.strip() for cell in place.split(_CELL) if cell.strip()]
    name = " ".join(cells[0].split()[:_LONGEST_PHRASE])
    if len(_words(name)) > 1 and _count(name, pieces) == 1:
        yield _encoded(name)
    for cell in cells[1:]:
        if len(cell) >= _SHORTEST_NUMBER and _count(cell, pieces) == 1:
            yield _encoded(cell)


def _count(phrase: str, pieces: Iterable[str]) -> int:
    whole = re.compile(rf"(?<!\w){re.escape(phrase.lower())}(?!\w)")
    return sum(len(whole.findall(piece)) for piece in pieces)


def _encoded(phrase: str) -> str:
    # "-" and "," have a meaning of their own in this kind of link.
    return quote(phrase, safe="").replace("-", "%2D")


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))
