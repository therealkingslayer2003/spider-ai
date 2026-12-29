"""Answer a question about one company from its own SEC filings.

Fixed steps: find the company at the SEC, index its current filings if they are not
indexed yet, search them, write the answer. No model chooses a step.
"""

import asyncio
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.agents.asset_thesis.rag.corpus_selector import SecFilingCorpusSelector
from app.agents.sec_analyst.answer import SecAnswerWriter
from app.agents.sec_analyst.links import PassageLinker
from app.agents.sec_analyst.search import SecAnalystSearch
from app.core.progress import report_step
from app.domain.schemas.sec_analyst import SecAnswer
from app.domain.schemas.thesis_rag import FilingCorpusVersion, FilingRetrievalRequest
from app.market_data.sec_edgar_provider import SecEdgarClient


@dataclass(frozen=True)
class CompanyFilings:
    cik: str
    name: str
    corpus: FilingCorpusVersion | None
    as_of: datetime


@dataclass(frozen=True)
class CompanyAnswer:
    company: str
    answer: SecAnswer


class CompanyFilingsReader:
    """The current filing set of a company, looked up again only when it is old.

    An unchanged set is found again by its corpus ID, so a lookup re-indexes nothing.
    """

    def __init__(
        self,
        sec: SecEdgarClient,
        selector: SecFilingCorpusSelector,
        *,
        max_age: timedelta,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sec = sec
        self._selector = selector
        self._max_age = max_age
        self._now = now
        self._known: dict[str, CompanyFilings] = {}
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def current(self, ticker: str) -> CompanyFilings | None:
        """None when the SEC lists no company under this ticker."""
        ticker = ticker.strip().upper()
        async with self._locks[ticker]:
            now = self._now()
            known = self._known.get(ticker)
            if known is not None and now - known.as_of < self._max_age:
                return known
            report_step("Checking the latest SEC filings")
            cik = await self._sec.resolve_cik(ticker)
            if cik is None:
                return None
            entity, filings = await self._sec.issuer_filings(cik, now)
            selection = await self._selector.prepare(
                asset=ticker, cik=cik, as_of=now, filings=filings
            )
            manifest = selection.manifest
            current = CompanyFilings(
                cik=cik,
                name=entity.name,
                corpus=(
                    FilingCorpusVersion(
                        corpus_id=manifest.corpus_id,
                        index_version=manifest.index_version,
                    )
                    if manifest and manifest.index_version
                    else None
                ),
                as_of=now,
            )
            self._known[ticker] = current
            return current


class SecAnalyst:
    def __init__(
        self,
        filings: CompanyFilingsReader,
        search: SecAnalystSearch,
        writer: SecAnswerWriter,
        *,
        top_k: int,
        links: PassageLinker | None = None,
    ) -> None:
        self._filings = filings
        self._search = search
        self._writer = writer
        self._top_k = top_k
        self._links = links

    async def answer(self, question: str, ticker: str) -> CompanyAnswer | None:
        """None when the ticker is not an SEC registrant."""
        company = await self._filings.current(ticker)
        if company is None:
            return None
        if company.corpus is None:
            return CompanyAnswer(
                company.name,
                SecAnswer(
                    status="insufficient_evidence",
                    facts=[],
                    reading=None,
                    missing=(
                        "The SEC has no recent 10-K, 10-Q or 8-K from this company."
                    ),
                    sources=[],
                ),
            )
        report_step("Searching the filings")
        bundle = await self._search.search(
            FilingRetrievalRequest(
                research_id=f"chat-{uuid4()}",
                question=question,
                asset=ticker.strip().upper(),
                issuer_cik=company.cik,
                as_of=company.as_of,
                corpus=company.corpus,
                top_k=self._top_k,
            )
        )
        report_step("Writing the answer")
        answer = await self._writer.write(bundle)
        if self._links is not None:
            answer = await self._links.link(answer, bundle)
        return CompanyAnswer(company.name, answer)
