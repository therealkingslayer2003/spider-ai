"""Read the filings the economic thesis compares, as located passages.

The retrieval corpus holds the latest filings. This reader adds what retrieval
cannot give: the whole results letter in order, the previous letter and report
to compare with, and the business-line tables tagged inside the reports.
"""

import asyncio
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from hashlib import sha256
from typing import Any, cast

from pydantic import HttpUrl

from app.agents.asset_thesis.evidence import filing_evidence_id
from app.agents.asset_thesis.rag.capabilities import (
    FilingChunkSplitter,
    FilingHtmlParser,
)
from app.agents.asset_thesis.rag.corpus_selector import accepted_at
from app.agents.asset_thesis.rag.identity import make_document_id
from app.domain.schemas.asset_thesis import FilingEvidence
from app.domain.schemas.economic_data import LineSource
from app.domain.schemas.thesis_rag import FilingDocument, FilingForm
from app.market_data.sec_business_lines import read_business_lines
from app.market_data.sec_edgar_provider import (
    SecEdgarClient,
    SecSourceNotFoundError,
    archive_base,
    is_results_filing,
)

logger = logging.getLogger(__name__)
_EXCERPT_CHARS = 500
# A results letter ends with legal text and full statements that code reads better.
_LETTER_END = re.compile(
    r"forward[- ]looking statements?|non-gaap financial measures|"
    r"actual results (?:may|could) differ|"
    r"condensed consolidated|consolidated (?:statements?|balance sheets?)|"
    r"webcast|conference call|about (?:the )?company",
    re.IGNORECASE,
)
# 8-K items that can change the picture whatever the figures say, gravest first:
# restated accounts, bankruptcy, delisting, change of control, leadership, write-down,
# auditor change, closed deal, new agreement.
_EVENT_ITEMS = ("4.02", "1.03", "3.01", "5.01", "5.02", "2.06", "4.01", "2.01", "1.01")
_EVENT_DAYS = 120
_ITEM = re.compile(r"\bitem\s+(\d\.\d\d)", re.IGNORECASE)
_EVENT_END = re.compile(r"^\W*(?:signatures?\b|exhibit index)", re.IGNORECASE)
_OUTLOOK_TABLE = re.compile(r"outlook[^\n]*\|", re.IGNORECASE)


@dataclass(frozen=True)
class Passage:
    """One located piece of a filing."""

    text: str
    section: str
    evidence: FilingEvidence


@dataclass
class ReadFiling:
    form: FilingForm
    filed_on: date
    period_end: date | None
    passages: list[Passage]


@dataclass
class RecentFilings:
    """The latest reports and letters with the ones before them."""

    letter: ReadFiling | None = None
    prior_letter: ReadFiling | None = None
    report: ReadFiling | None = None
    prior_report: ReadFiling | None = None
    lines: LineSource | None = None
    prior_lines: LineSource | None = None
    annual_lines: LineSource | None = None
    events: list[Passage] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)


class RecentFilingsReader:
    def __init__(
        self,
        client: SecEdgarClient,
        parser: FilingHtmlParser,
        splitter: FilingChunkSplitter,
        *,
        letter_max_chars: int,
        max_events: int,
    ) -> None:
        self._client = client
        self._parser = parser
        self._splitter = splitter
        self._letter_max_chars = letter_max_chars
        self._max_events = max_events

    async def read(
        self, *, cik: str, as_of: datetime, filings: list[dict[str, Any]]
    ) -> RecentFilings:
        """``filings`` are already limited to those available by ``as_of``."""
        result = RecentFilings()
        ordered = sorted(
            filings,
            key=lambda row: (row["filingDate"], row.get("acceptanceDateTime", "")),
            reverse=True,
        )
        reports = [r for r in ordered if r.get("form") in ("10-K", "10-Q")]
        if reports:
            latest = reports[0]
            result.report, html = await self._report(cik, as_of, latest)
            result.lines = await _line_source(cik, latest, html)
            same_form = [r for r in reports[1:] if r["form"] == latest["form"]]
            if same_form:
                before = same_form[0]
                result.prior_report, html = await self._report(cik, as_of, before)
                result.prior_lines = await _line_source(cik, before, html)
            annual = next((r for r in reports if r["form"] == "10-K"), None)
            if annual is not None and annual is not latest:
                html = await self._client.document(_primary_url(cik, annual))
                result.annual_lines = await _line_source(cik, annual, html)
            elif annual is latest:
                result.annual_lines = result.lines
        else:
            result.gaps.append("No 10-K or 10-Q is available by as_of.")
        if result.lines is None or not result.lines.lines:
            result.gaps.append("The latest report tags no revenue by business line.")

        result.events = await self._events(cik, as_of, ordered)
        letters: list[ReadFiling] = []
        for row in [r for r in ordered if is_results_filing(r)][:4]:
            letter = await self._letter(cik, as_of, row)
            if letter is not None:
                letters.append(letter)
            if len(letters) == 2:
                break
        result.letter = letters[0] if letters else None
        result.prior_letter = letters[1] if len(letters) > 1 else None
        if result.letter is None:
            result.gaps.append("No results letter was found in the latest 8-Ks.")
        return result

    async def _events(
        self, cik: str, as_of: datetime, ordered: list[dict[str, Any]]
    ) -> list[Passage]:
        """What recent 8-Ks announced, such as a new chief executive.

        Retrieval misses these: a question about risks does not sound like a
        sentence about a resignation.
        """
        since = as_of.date() - timedelta(days=_EVENT_DAYS)
        found = []
        for row in ordered:
            items = str(row.get("items") or "").split(",")
            ranks = [_EVENT_ITEMS.index(i) for i in items if i in _EVENT_ITEMS]
            recent = date.fromisoformat(row["filingDate"]) >= since
            if row.get("form") == "8-K" and ranks and recent:
                found.append((min(ranks), row))
        passages = []
        for _, row in sorted(found, key=lambda pair: pair[0])[: self._max_events]:
            url = _primary_url(cik, row)
            try:
                html = await self._client.document(url)
            except SecSourceNotFoundError:
                continue
            read = await self._passages(cik, as_of, row, url, None, html)
            passages += _event_body(read)
        return passages

    async def _report(
        self, cik: str, as_of: datetime, row: dict[str, Any]
    ) -> tuple[ReadFiling, bytes]:
        url = _primary_url(cik, row)
        html = await self._client.document(url)
        passages = await self._passages(cik, as_of, row, url, None, html)
        return _read(row, passages), html

    async def _letter(
        self, cik: str, as_of: datetime, row: dict[str, Any]
    ) -> ReadFiling | None:
        """EX-99 documents of one results announcement, without the statements."""
        passages: list[Passage] = []
        used = 0
        exhibits = await self._client.html_exhibits(cik, row["accessionNumber"])
        for exhibit in exhibits:
            if not exhibit.exhibit_type.startswith("EX-99"):
                continue
            try:
                html = await self._client.document(exhibit.url)
            except SecSourceNotFoundError:
                continue
            found = await self._passages(
                cik, as_of, row, exhibit.url, exhibit.exhibit_type, html
            )
            for passage in found[: _letter_end(found)]:
                if used + len(passage.text) > self._letter_max_chars:
                    break
                used += len(passage.text)
                passages.append(passage)
        return _read(row, passages) if passages else None

    async def _passages(
        self,
        cik: str,
        as_of: datetime,
        row: dict[str, Any],
        url: str,
        exhibit: str | None,
        html: bytes,
    ) -> list[Passage]:
        accession = str(row["accessionNumber"])
        filename = url.rsplit("/", 1)[-1]
        document = FilingDocument(
            document_id=make_document_id(cik, accession, filename),
            issuer_cik=cik,
            accession_number=accession,
            filename=filename,
            form=cast(FilingForm, row["form"]),
            exhibit_type=exhibit,
            source_url=HttpUrl(url),
            published_at=accepted_at(row),
            content_sha256=sha256(html).hexdigest(),
        )
        parsed = await self._parser.parse(document, html)
        chunks = await self._splitter.split(parsed)
        return [
            Passage(
                text=chunk.text,
                section=" > ".join(chunk.section_path),
                evidence=FilingEvidence(
                    evidence_id=filing_evidence_id(chunk.chunk_id),
                    url=url,
                    retrieved_at=as_of,
                    form=document.form,
                    accession_number=accession,
                    filed_on=document.published_at.date(),
                    passage_locator=chunk.source_locator,
                    excerpt=chunk.text[:_EXCERPT_CHARS],
                    exhibit=exhibit,
                ),
            )
            for chunk in chunks
        ]


def _event_body(passages: list[Passage]) -> list[Passage]:
    """The announcement itself, without the cover page and the signatures."""
    start = next(
        (
            i
            for i, p in enumerate(passages)
            if any(number in _EVENT_ITEMS for number in _ITEM.findall(p.text))
        ),
        None,
    )
    if start is None:
        return []
    kept = []
    for passage in passages[start : start + 3]:
        items = _ITEM.findall(passage.text[:40])
        if _EVENT_END.search(passage.text) or any(i not in _EVENT_ITEMS for i in items):
            break
        kept.append(passage)
    return kept


def _letter_end(passages: list[Passage]) -> int:
    """Where the legal part starts, unless the outlook table still follows.

    Some letters open with a legal note, and a footnote about non-GAAP measures
    may stand right before the outlook.
    """
    for index in range(6, len(passages)):
        following = passages[index + 1 : index + 5]
        if _LETTER_END.search(passages[index].text[:200]) and not any(
            _OUTLOOK_TABLE.search(p.text) for p in following
        ):
            return index
    return len(passages)


def _primary_url(cik: str, row: dict[str, Any]) -> str:
    return f"{archive_base(cik, row['accessionNumber'])}/{row['primaryDocument']}"


def _read(row: dict[str, Any], passages: list[Passage]) -> ReadFiling:
    period = row.get("reportDate")
    return ReadFiling(
        form=cast(FilingForm, row["form"]),
        filed_on=date.fromisoformat(row["filingDate"]),
        period_end=date.fromisoformat(period) if period else None,
        passages=passages,
    )


async def _line_source(cik: str, row: dict[str, Any], html: bytes) -> LineSource:
    lines, profit = await asyncio.to_thread(read_business_lines, html)
    return LineSource(
        form=row["form"],
        accession_number=row["accessionNumber"],
        filed_on=date.fromisoformat(row["filingDate"]),
        url=_primary_url(cik, row),
        lines=lines,
        profit_concept=profit,
    )
