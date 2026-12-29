from datetime import UTC, date, datetime

import pytest

from app.agents.asset_thesis.rag.html_parser import SecHtmlFilingParser
from app.agents.asset_thesis.rag.table_labels import (
    FilingTableLabeller,
    label_document,
    label_passage,
    read_labelled_row,
)
from app.domain.schemas.thesis_rag import (
    FilingDocument,
    FilingDocumentVersion,
    FilingEvidenceExcerpt,
    FilingEvidenceSource,
)

PUBLISHED = datetime(2026, 10, 28, tzinfo=UTC)
URL = "https://www.sec.gov/Archives/edgar/data/123/1/report.htm"
VERSION = FilingDocumentVersion(document_id="doc-1", content_sha256="a" * 64)
DOCUMENT = FilingDocument(
    document_id="doc-1",
    content_sha256="a" * 64,
    issuer_cik="0000000123",
    accession_number="0000000123-26-000001",
    filename="report.htm",
    form="10-Q",
    source_url=URL,
    published_at=PUBLISHED,
)

# Oldest year first, and "$" and "%" in cells of their own, as Ford prints it.
SEGMENT = """
<table>
<tr><td></td><td colspan="9">Third Quarter</td>
 <td colspan="6">First Nine Months</td></tr>
<tr><td>Key Metrics</td><td colspan="3">2025</td><td colspan="3">2026</td>
 <td colspan="3">H / (L)</td><td colspan="3">2025</td><td colspan="3">2026</td></tr>
<tr><td>Revenue</td><td>$</td><td>1,783</td><td></td><td>$</td><td>1,223</td><td></td>
 <td>$</td><td>(561</td><td>)</td><td>$</td><td>5,382</td><td></td>
 <td>$</td><td>3,481</td><td></td></tr>
<tr><td>Margin</td><td colspan="2">(79.1)</td><td>%</td><td colspan="2">(86.5)</td>
 <td>%</td><td colspan="2">(7.4)</td><td>ppts</td><td colspan="2">(66.7)</td>
 <td>%</td><td colspan="2">(79.1)</td><td>%</td></tr>
</table>"""


async def _labels(html: str) -> list[str]:
    parsed = await SecHtmlFilingParser().parse(
        DOCUMENT, f"<html><body>{html}</body></html>".encode()
    )
    return [row.text for row in label_document(parsed).values()]


async def test_each_number_gets_the_headings_above_its_own_column() -> None:
    assert await _labels(SEGMENT) == [
        "Revenue: Third Quarter 2025 = $1,783; Third Quarter 2026 = $1,223; "
        "Third Quarter H / (L) = $(561); First Nine Months 2025 = $5,382; "
        "First Nine Months 2026 = $3,481",
        "Margin: Third Quarter 2025 = (79.1)%; Third Quarter 2026 = (86.5)%; "
        "Third Quarter H / (L) = (7.4) ppts; First Nine Months 2025 = (66.7)%; "
        "First Nine Months 2026 = (79.1)%",
    ]


async def test_a_heading_further_down_replaces_the_first() -> None:
    html = """<table>
    <tr><td></td><td>June 30, 2026</td></tr><tr><td>Cash</td><td>10</td></tr>
    <tr><td></td><td>December 31, 2025</td></tr><tr><td>Cash</td><td>20</td></tr>
    </table>"""
    assert await _labels(html) == [
        "Cash: June 30, 2026 = 10",
        "Cash: December 31, 2025 = 20",
    ]


async def test_repeated_change_columns_are_named_by_the_period_before_them() -> None:
    html = """<table>
    <tr><td></td><td>Q3 2026</td><td>Q3 2025</td><td>Change</td>
     <td>9M 2026</td><td>9M 2025</td><td>Change</td></tr>
    <tr><td>Sales</td><td>5</td><td>4</td><td>1</td><td>9</td><td>7</td><td>2</td></tr>
    </table>"""
    assert await _labels(html) == [
        "Sales: Q3 2026 = 5; Q3 2025 = 4; Change (next to Q3 2025) = 1; "
        "9M 2026 = 9; 9M 2025 = 7; Change (next to 9M 2025) = 2"
    ]


async def test_an_amount_and_its_share_may_use_one_heading() -> None:
    html = """<table>
    <tr><td></td><td colspan="3">2026</td></tr>
    <tr><td>Tax</td><td>4,215</td><td>21.0</td><td>%</td></tr></table>"""
    assert await _labels(html) == ["Tax: 2026 = 4,215; 2026 = 21.0%"]


@pytest.mark.parametrize(
    "rows",
    [
        # No heading at all.
        "<tr><td>Cash</td><td>10</td><td>20</td></tr>",
        # Two columns under one heading.
        "<tr><td></td><td colspan='2'>2026</td></tr>"
        "<tr><td>Cash</td><td>10</td><td>20</td></tr>",
        # A number outside every heading.
        "<tr><td></td><td>2026</td></tr><tr><td>Cash</td><td>10</td><td>20</td></tr>",
        # One number under two headings.
        "<tr><td></td><td>2026</td><td>2025</td></tr>"
        "<tr><td>Cash</td><td colspan='2'>10</td></tr>",
        # In a running balance the column before does not date the change.
        "<tr><td></td><td>End 2024</td><td>Changes</td><td>End 2025</td>"
        "<td>Changes</td></tr>"
        "<tr><td>Loans</td><td>1</td><td>2</td><td>3</td><td>4</td></tr>",
    ],
)
async def test_unclear_columns_keep_the_plain_table(rows: str) -> None:
    assert await _labels(f"<table>{rows}</table>") == []


async def test_only_the_passages_own_rows_are_replaced() -> None:
    html = """<table><tr><td></td><td>2026</td></tr>
    <tr><td>Total</td><td>1</td></tr></table>
    <table><tr><td></td><td>2025</td></tr><tr><td>Total</td><td>1</td></tr></table>"""
    parsed = await SecHtmlFilingParser().parse(
        DOCUMENT, f"<html><body>{html}</body></html>".encode()
    )
    rows = label_document(parsed)
    second = list(rows)[1]
    text = "Notes\nTotal | 1\nTotal | 2"
    assert label_passage(text, f"heading;{second}", rows) == (
        "Notes\nTotal: 2025 = 1\nTotal | 2"
    )
    assert label_passage(text, "elsewhere", rows) == text


async def test_a_labelled_row_can_be_read_back() -> None:
    parsed = await SecHtmlFilingParser().parse(
        DOCUMENT, f"<html><body>{SEGMENT}</body></html>".encode()
    )
    for row in label_document(parsed).values():
        read = read_labelled_row(row.text)
        assert read is not None and read.name == row.name
        assert [(c.label, c.text) for c in read.cells] == [
            (c.label, c.text) for c in row.cells
        ]
    less = read_labelled_row("Less: Net income: 2026 = 124; 2025 = 74")
    assert less is not None and less.name == "Less: Net income"
    assert read_labelled_row("Revenue | 1 | 2") is None
    assert read_labelled_row("Note: revenue rose.") is None


class _Store:
    def __init__(self, raw: bytes | None) -> None:
        self.raw = raw
        self.reads = 0

    async def read(self, document: FilingDocumentVersion) -> bytes:
        self.reads += 1
        if self.raw is None:
            raise FileNotFoundError("filing")
        return self.raw


class _Metadata:
    async def get_document(self, version: FilingDocumentVersion) -> FilingDocument:
        return DOCUMENT


def _excerpt(text: str, locator: str) -> FilingEvidenceExcerpt:
    return FilingEvidenceExcerpt(
        rank=1,
        chunk_id="c",
        text=text,
        source=FilingEvidenceSource(
            document=VERSION,
            accession_number="0000000123-26-000001",
            filename="report.htm",
            form="10-Q",
            source_url=URL,
            published_at=PUBLISHED,
            report_period_end=date(2026, 9, 30),
            source_locator=locator,
        ),
    )


async def test_labeller_reads_a_filing_once_and_keeps_the_filing_text() -> None:
    raw = f"<html><body>{SEGMENT}</body></html>".encode()
    rows = label_document(await SecHtmlFilingParser().parse(DOCUMENT, raw))
    revenue = next(iter(rows.values()))
    store = _Store(raw)
    labeller = FilingTableLabeller(
        store,  # type: ignore[arg-type]
        _Metadata(),  # type: ignore[arg-type]
        SecHtmlFilingParser(),
        max_documents=1,
    )
    table = _excerpt(revenue.plain, revenue.locator)
    prose = _excerpt("No table here.", "body")
    for _ in range(2):
        labelled, untouched = await labeller.label([table, prose])
    assert labelled.text == revenue.plain
    assert labelled.labelled_text == revenue.text
    assert untouched.labelled_text == ""
    assert store.reads == 1


async def test_an_unreadable_filing_keeps_plain_tables() -> None:
    labeller = FilingTableLabeller(
        _Store(None),  # type: ignore[arg-type]
        _Metadata(),  # type: ignore[arg-type]
        SecHtmlFilingParser(),
        max_documents=1,
    )
    table = _excerpt("Revenue | 1 | 2", "row")
    assert await labeller.label([table]) == [table]
