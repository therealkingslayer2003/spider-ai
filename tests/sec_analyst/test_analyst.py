import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest

from app.agents.asset_thesis.rag.corpus_selector import CorpusSelection
from app.agents.sec_analyst.analyst import CompanyFilingsReader, SecAnalyst
from app.domain.schemas.thesis_data import SecEntity
from app.domain.schemas.thesis_rag import FilingCorpusManifest
from tests.sec_analyst.test_search import AS_OF, VERSION

CIK = "0000000123"


class _Clock:
    now = AS_OF

    def __call__(self):
        return self.now


def _reader(
    clock: _Clock, *, cik: str | None = CIK, indexed: bool = True
) -> tuple[CompanyFilingsReader, AsyncMock]:
    sec, selector = AsyncMock(), AsyncMock()
    sec.resolve_cik.return_value = cik
    sec.issuer_filings.return_value = (SecEntity(cik=CIK, name="Test Inc"), [])
    manifest = FilingCorpusManifest(
        corpus_id="c",
        asset="TEST",
        issuer_cik=CIK,
        as_of=AS_OF,
        documents=[VERSION],
        index_version="i",
        status="ready",
    )
    selector.prepare.return_value = CorpusSelection(
        manifest=manifest if indexed else None
    )
    reader = CompanyFilingsReader(
        sec, selector, max_age=timedelta(minutes=60), now=clock
    )
    return reader, selector


@pytest.mark.asyncio
async def test_filings_are_looked_up_once_until_they_are_old() -> None:
    clock = _Clock()
    reader, selector = _reader(clock)
    first, second = await asyncio.gather(reader.current("test"), reader.current("TEST"))
    assert first is second
    assert first is not None and first.corpus is not None
    selector.prepare.assert_awaited_once()

    clock.now = AS_OF + timedelta(minutes=61)
    await reader.current("TEST")
    assert selector.prepare.await_count == 2


@pytest.mark.asyncio
async def test_the_question_is_searched_in_the_current_filings() -> None:
    reader, _ = _reader(_Clock())
    search, writer = AsyncMock(), AsyncMock()
    result = await SecAnalyst(reader, search, writer, top_k=20).answer("Why?", "test")
    request = search.search.await_args.args[0]
    assert (request.question, request.asset, request.top_k) == ("Why?", "TEST", 20)
    assert request.corpus.corpus_id == "c"
    writer.write.assert_awaited_once_with(search.search.return_value)
    assert result is not None and result.company == "Test Inc"


@pytest.mark.asyncio
async def test_unlisted_ticker_and_company_without_filings() -> None:
    search, writer = AsyncMock(), AsyncMock()
    unlisted, _ = _reader(_Clock(), cik=None)
    assert await SecAnalyst(unlisted, search, writer, top_k=1).answer("?", "X") is None
    empty, _ = _reader(_Clock(), indexed=False)
    result = await SecAnalyst(empty, search, writer, top_k=1).answer("?", "X")
    assert result is not None and result.answer.status == "insufficient_evidence"
    search.search.assert_not_awaited()
