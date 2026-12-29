"""Write each number of a filing table with its own column heading.

As plain text a table row is ``EBIT | (1,410) | (1,058)``, and a model has to count
columns across several heading rows to tell which number belongs to which period.
The parser knows which columns every cell covers, so code can write
``EBIT: Third Quarter 2025 = (1,410); Third Quarter 2026 = (1,058)`` instead.

Only the layout is used, nothing about companies or forms. A wrong label is worse than
none, so a table or row whose columns cannot be told apart keeps its plain text.
"""

import asyncio
import logging
import re
from collections import Counter, OrderedDict, defaultdict, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from app.agents.asset_thesis.rag.capabilities import (
    FilingHtmlParser,
    FilingMetadataRepository,
    RawFilingStore,
)
from app.domain.schemas.thesis_rag import (
    FilingDocumentVersion,
    FilingEvidenceExcerpt,
    ParsedFilingDocument,
    ParsedFilingTableCell,
    ParsedFilingTableRow,
)

logger = logging.getLogger(__name__)
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_ONLY_YEAR = re.compile(r"(?:19|20)\d{2}")
_NUMBER = r"[-–—(]?\s*[$€£]?\s*[-–—(]?\s*\d[\d,]*(?:\.\d+)?\s*\)?\s*%?\s*\)?"
# A number, a range such as "3.70% - 4.22%", or a dash for nothing.
_VALUE = re.compile(rf"{_NUMBER}(?:\s*[-–—]\s*{_NUMBER})?|[-–—]")
_CHANGE = re.compile(r"change|increase|decrease|variance|growth", re.IGNORECASE)
_CURRENCY = re.compile(r"[$€£]")
_SUFFIX = re.compile(r"\)|\)?\s*%\s*\)?|ppts?|pts?|bps|x", re.IGNORECASE)
_UNIT_NOTE = re.compile(r"\(?\s*(?:[$€£]|dollars\s+)?\s*in\s+\w+", re.IGNORECASE)
_LOCATOR_BREAK = re.compile(r";|\.\.")


@dataclass(frozen=True)
class LabelledCell:
    label: str
    text: str
    locator: str


@dataclass(frozen=True)
class LabelledRow:
    locator: str
    plain: str
    name: str
    cells: tuple[LabelledCell, ...]

    @property
    def text(self) -> str:
        return f"{self.name}: " + "; ".join(
            f"{cell.label} = {cell.text}" for cell in self.cells
        )


def _visible(row: ParsedFilingTableRow) -> list[ParsedFilingTableCell]:
    return [cell for cell in row.cells if cell.text]


def _is_value(text: str) -> bool:
    return bool(_VALUE.fullmatch(text)) and not _ONLY_YEAR.fullmatch(text)


def _has_values(cells: Sequence[ParsedFilingTableCell]) -> bool:
    return any(_is_value(cell.text) for cell in cells[1:])


def _headings(cells: Sequence[ParsedFilingTableCell]) -> list[ParsedFilingTableCell]:
    """Column headings of a row; the first column names the rows, not a period."""
    return [
        cell for cell in cells if cell.column > 0 and not _UNIT_NOTE.match(cell.text)
    ]


def _label(
    cell: ParsedFilingTableCell, header: Sequence[Sequence[ParsedFilingTableCell]]
) -> str | None:
    """The headings above a cell, or None when two of one row claim it."""
    parts: list[str] = []
    for row in header:
        above = [
            heading.text
            for heading in row
            if heading.column < cell.column + cell.colspan
            and cell.column < heading.column + heading.colspan
        ]
        if len(above) > 1:
            return None
        parts += above
    return " ".join(parts)


def label_table(rows: Sequence[ParsedFilingTableRow]) -> list[LabelledRow]:
    """Rows that can be labelled; none when the columns are not clearly told apart."""
    lines = [(row, cells) for row in rows if (cells := _visible(row))]
    first = next((i for i, (_, cells) in enumerate(lines) if _has_values(cells)), None)
    if first is None:
        return []
    header = [found for _, cells in lines[:first] if (found := _headings(cells))]
    labelled: list[LabelledRow] = []
    new_header = False
    for row, cells in lines[first:]:
        if not _has_values(cells):
            # Some tables repeat their heading further down for another period.
            headings = _headings(cells)
            if any(_YEAR.search(cell.text) for cell in headings):
                header = [*header, headings] if new_header else [headings]
                new_header = True
            elif new_header and headings:
                header = [*header, headings]
            continue
        new_header = False
        found = _label_row(row, cells, header)
        if found is None:
            return []
        if found.cells:
            labelled.append(found)
    return labelled


def _label_row(
    row: ParsedFilingTableRow,
    cells: Sequence[ParsedFilingTableCell],
    header: Sequence[Sequence[ParsedFilingTableCell]],
) -> LabelledRow | None:
    """The row, without cells when only this row is unclear, None when the table is."""
    plain = " | ".join(cell.text for cell in cells)
    unclear = LabelledRow(row.source_locator, plain, "", ())
    name, *rest = cells
    if _is_value(name.text) or _CURRENCY.fullmatch(name.text):
        return unclear
    found: list[LabelledCell] = []
    currency = ""
    after_number = False
    for cell in rest:
        if _CURRENCY.fullmatch(cell.text):
            currency = cell.text
            continue
        if after_number and _SUFFIX.fullmatch(cell.text):
            space = " " if cell.text[0].isalpha() else ""
            last = found[-1]
            found[-1] = replace(last, text=f"{last.text}{space}{cell.text}")
            after_number = False
            continue
        number = _is_value(cell.text)
        label = _label(cell, header)
        if not label:
            return None if number else unclear
        found.append(LabelledCell(label, currency + cell.text, cell.source_locator))
        currency = ""
        after_number = number
    found = _name_repeated_changes(found)
    if _repeated(found):
        return None
    return LabelledRow(row.source_locator, plain, name.text, tuple(found))


def _repeated(cells: Sequence[LabelledCell]) -> set[str]:
    """Labels used twice; "2025 = $4,215; 2025 = 21.0%" is an amount and its share."""
    counts = Counter((cell.label, "%" in cell.text) for cell in cells)
    return {label for (label, _), count in counts.items() if count > 1}


def _name_repeated_changes(cells: list[LabelledCell]) -> list[LabelledCell]:
    """Tell a quarter's "Change" from the nine months' by the column before it.

    Only after two compared columns: in a running balance (opening balance, changes,
    closing balance, changes) the column before says nothing about the change.
    """
    repeated = _repeated(cells)
    if not repeated:
        return cells
    result: list[LabelledCell] = []
    compared: list[str] = []
    after_change = False
    for cell in cells:
        if not _CHANGE.search(cell.label):
            compared = [cell.label] if after_change else [*compared, cell.label]
            after_change = False
        else:
            after_change = True
            if cell.label in repeated and len(set(compared)) > 1:
                cell = replace(cell, label=f"{cell.label} (next to {compared[-1]})")
        result.append(cell)
    return result


def label_document(document: ParsedFilingDocument) -> dict[str, LabelledRow]:
    """Every row that can be labelled, by its place in the filing."""
    return {
        row.locator: row
        for block in document.blocks
        if block.table_rows
        for row in label_table(block.table_rows)
    }


def label_passage(
    text: str, source_locator: str, rows: Mapping[str, LabelledRow]
) -> str:
    """The passage with its table rows labelled; every other line stays as it is."""
    waiting: defaultdict[str, deque[LabelledRow]] = defaultdict(deque)
    for locator in _LOCATOR_BREAK.split(source_locator):
        if (row := rows.get(locator)) is not None:
            waiting[row.plain].append(row)
    return "\n".join(
        waiting[line].popleft().text if waiting.get(line) else line
        for line in text.split("\n")
    )


def read_labelled_row(line: str) -> LabelledRow | None:
    """A line written by ``LabelledRow.text``, or None for any other line."""
    # A row name may hold a colon itself: "Less: Net income: 2026 = 124".
    name = line.partition(" = ")[0].rpartition(": ")[0]
    pairs = [cell.partition(" = ") for cell in line[len(name) + 2 :].split("; ")]
    if not name or not all(label and value for label, _, value in pairs):
        return None
    cells = tuple(LabelledCell(label, value, "") for label, _, value in pairs)
    return LabelledRow("", line, name, cells)


class FilingTableLabeller:
    """Label the tables of retrieved passages from the stored filing.

    Nothing is indexed again: a passage already records where its rows are in the
    filing. The labels of recently used filings are kept in memory.
    """

    def __init__(
        self,
        raw_store: RawFilingStore,
        metadata: FilingMetadataRepository,
        parser: FilingHtmlParser,
        *,
        max_documents: int,
    ) -> None:
        if max_documents <= 0:
            raise ValueError("Table labels need room for at least one filing")
        self._raw_store = raw_store
        self._metadata = metadata
        self._parser = parser
        self._max_documents = max_documents
        self._known: OrderedDict[str, dict[str, LabelledRow]] = OrderedDict()

    async def label(
        self, excerpts: Sequence[FilingEvidenceExcerpt]
    ) -> list[FilingEvidenceExcerpt]:
        """Add ``labelled_text``; a filing that cannot be read keeps plain tables."""
        versions = {
            item.source.document.content_sha256: item.source.document
            for item in excerpts
            if " | " in item.text
        }
        found = dict(
            zip(
                versions,
                await asyncio.gather(*map(self._rows, versions.values())),
                strict=True,
            )
        )
        result = []
        for item in excerpts:
            rows = found.get(item.source.document.content_sha256, {})
            text = label_passage(item.text, item.source.source_locator, rows)
            result.append(
                item.model_copy(
                    update={"labelled_text": text if text != item.text else ""}
                )
            )
        return result

    async def _rows(self, version: FilingDocumentVersion) -> dict[str, LabelledRow]:
        key = version.content_sha256
        if key in self._known:
            self._known.move_to_end(key)
            return self._known[key]
        try:
            document = await self._metadata.get_document(version)
            if document is None:
                raise ValueError("The filing is not stored")
            parsed = await self._parser.parse(
                document, await self._raw_store.read(version)
            )
            rows = await asyncio.to_thread(label_document, parsed)
        except Exception:
            logger.warning(
                "sec_analyst.table_labels.failed document_id=%s",
                version.document_id,
                exc_info=True,
            )
            return {}
        self._known[key] = rows
        while len(self._known) > self._max_documents:
            self._known.popitem(last=False)
        return rows
