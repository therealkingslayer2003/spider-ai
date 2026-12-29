from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from app.agents.asset_thesis.rag.contextualizer import (
    FilingChunkContextualizer,
    PassageContext,
    PassageContexts,
)
from app.agents.asset_thesis.rag.identity import make_index_version
from app.agents.asset_thesis.rag.reranking import LexicalFilingReranker
from app.domain.schemas.thesis_rag import (
    FilingChunk,
    FilingDocument,
    FilingDocumentVersion,
    FilingVectorMatch,
)
from app.infrastructure.db.database import Database
from app.infrastructure.db.filing_metadata_repository import (
    SqlFilingMetadataRepository,
)

SHA = "a" * 64


def _document(name: str, exhibit: str | None) -> FilingDocument:
    return FilingDocument(
        document_id=name,
        content_sha256=SHA,
        issuer_cik="0000000123",
        accession_number="0000000123-26-000001",
        filename=f"{name}.htm",
        form="8-K",
        exhibit_type=exhibit,
        source_url="https://www.sec.gov/Archives/edgar/data/123/1/report.htm",
        published_at=datetime(2026, 10, 28, tzinfo=UTC),
        report_period_end=date(2026, 9, 30),
    )


def _chunk(document: str, position: int, section: Sequence[str] = ()) -> FilingChunk:
    return FilingChunk(
        chunk_id=f"{document}-{position}",
        document=FilingDocumentVersion(document_id=document, content_sha256=SHA),
        text=f"Text {document} {position}",
        section_path=list(section),
        position=position,
        source_locator="body",
        token_count=3,
        parser_version="p",
        splitter_version="s",
    )


class _Store:
    def __init__(self) -> None:
        self.saved: dict[tuple[str, str], str] = {}

    async def get_contexts(self, chunk_ids: Sequence[str], version: str) -> dict:
        return {
            chunk_id: self.saved[chunk_id, version]
            for chunk_id in chunk_ids
            if (chunk_id, version) in self.saved
        }

    async def save_contexts(self, contexts: Mapping[str, str], version: str) -> None:
        self.saved.update({(key, version): text for key, text in contexts.items()})


class _Model:
    def __init__(self, *replies: list[tuple[int, str]] | None) -> None:
        self.replies = list(replies)
        self.prompts: list[str] = []

    async def generate(self, message: str, **_: Any) -> PassageContexts:
        self.prompts.append(message)
        reply = self.replies.pop(0)
        if reply is None:
            raise RuntimeError("model is down")
        return PassageContexts(
            contexts=[PassageContext(number=n, context=text) for n, text in reply]
        )


def _writer(
    store: _Store, model: _Model, *, group_size: int = 2, max_chars: int = 600
) -> FilingChunkContextualizer:
    return FilingChunkContextualizer(
        store,
        model,  # type: ignore[arg-type]
        model="m",
        group_size=group_size,
        max_chars=max_chars,
        skip_exhibits=["EX-10"],
    )


FILING = "TEST 8-K press release or investor letter (EX-99.1) filed 2026-10-28"


async def test_only_exhibit_passages_without_a_heading_get_a_context() -> None:
    documents = [
        _document("filing", None),
        _document("release", "EX-99.1"),
        _document("contract", "EX-10.1"),
    ]
    chunks = [
        _chunk("filing", 0),
        _chunk("release", 0),
        _chunk("release", 1, ["Outlook"]),
        _chunk("release", 2),
        _chunk("contract", 0),
    ]
    store = _Store()
    model = _Model([(1, "Opening  words")], [(1, "Next quarter's forecast")])
    result = await _writer(store, model).contextualize("TEST", documents, chunks)

    assert [chunk.context for chunk in result] == [
        "",
        f"{FILING}\nOpening words",
        "",
        f"{FILING}\nNext quarter's forecast",
        "",
    ]
    assert [chunk.text for chunk in result] == [chunk.text for chunk in chunks]
    # The model reads what stands just before the passage.
    assert "Text release 1" in model.prompts[1]


async def test_an_interrupted_run_resumes_and_a_finished_one_is_reused() -> None:
    chunks = [_chunk("release", position) for position in range(4)]
    documents = [_document("release", "EX-99.1")]
    store = _Store()
    first = _writer(store, _Model([(1, "a"), (2, "b")], [(1, "c"), (2, "d")]))
    done = await first.contextualize("TEST", documents, chunks)
    del store.saved["release-3", first.version]

    second = _Model([(1, "c"), (2, "d")])
    assert await _writer(store, second).contextualize("TEST", documents, chunks) == done
    assert len(second.prompts) == 1


async def test_skipped_passages_are_asked_again_then_keep_the_filing_line() -> None:
    chunks = [_chunk("release", 0), _chunk("release", 1)]
    documents = [_document("release", "EX-99.1")]
    # The second request lists only passage 2, which is then number 1.
    model = _Model([(1, "a"), (7, "stray")], [(1, "b")])
    result = await _writer(_Store(), model).contextualize("TEST", documents, chunks)
    assert [c.context for c in result] == [f"{FILING}\na", f"{FILING}\nb"]
    assert "Text release 0" in model.prompts[0]
    assert '<passage number="2"' not in model.prompts[1]

    down = _Model(None, None)
    result = await _writer(_Store(), down).contextualize("TEST", documents, chunks)
    assert [c.context for c in result] == [FILING, FILING]


async def test_long_contexts_are_cut_at_a_word() -> None:
    model = _Model([(1, "word " * 100)])
    result = await _writer(_Store(), model, max_chars=100).contextualize(
        "TEST", [_document("release", "EX-99.1")], [_chunk("release", 0)]
    )
    assert len(result[0].context) <= 100
    assert result[0].context.endswith("word")


async def test_saved_contexts_belong_to_one_version(tmp_path: Path) -> None:
    database = Database(tmp_path / "test.db")
    repository = SqlFilingMetadataRepository(database)
    await repository.save_contexts({"a": "first", "b": "other"}, "v1")
    await repository.save_contexts({"a": "second"}, "v1")
    await repository.save_contexts({"a": "newer"}, "v2")
    assert await repository.get_contexts(["a", "b", "c"], "v1") == {
        "a": "first",
        "b": "other",
    }
    assert await repository.get_contexts(["a", "b"], "v2") == {"a": "newer"}
    await database.close()


def test_keyword_ranking_reads_the_context() -> None:
    chunks = {c.chunk_id: c for c in (_chunk("x", 0), _chunk("x", 1), _chunk("x", 2))}
    chunks["x-2"] = chunks["x-2"].model_copy(update={"context": "buyer forecast"})
    ranked = LexicalFilingReranker(dense_weight=0, numeric_table_bonus=0).rerank(
        "buyer forecast",
        [FilingVectorMatch(chunk_id=key, distance=0.1) for key in chunks],
        chunks,
    )
    assert ranked[0].chunk_id == "x-2"


def test_contexts_change_the_index_version_only_when_used() -> None:
    parts = {
        "embedding_model_version": "e",
        "parser_version": "p",
        "splitter_version": "s",
    }
    plain = make_index_version(**parts)
    assert make_index_version(**parts, context_version=None) == plain
    assert make_index_version(**parts, context_version="c") != plain
