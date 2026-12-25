from app.agents.sec_analyst.units import stated_units, table_units
from app.domain.schemas.thesis_rag import FilingChunk, FilingDocumentVersion


def _chunk(document: str, text: str) -> FilingChunk:
    return FilingChunk(
        chunk_id=f"{document}-{text}",
        document=FilingDocumentVersion(document_id=document, content_sha256="a" * 64),
        text=text,
        position=0,
        source_locator="body",
        token_count=1,
        parser_version="p",
        splitter_version="s",
    )


def test_units_are_read_only_from_table_headings() -> None:
    assert stated_units("(in thousands, except per share data)") == ["thousands"]
    assert stated_units("(Dollars in Millions)") == ["millions"]
    assert stated_units("We invested in millions of homes.") == []


def test_a_document_has_a_unit_only_when_it_keeps_to_one() -> None:
    chunks = [
        *(_chunk("one", f"(in thousands) {i}") for i in range(4)),
        _chunk("one", "(in millions) 5"),
        _chunk("mixed", "(in thousands)"),
        _chunk("mixed", "(in millions)"),
        _chunk("none", "Sales rose."),
    ]
    assert table_units(chunks) == {"one": "thousands"}
