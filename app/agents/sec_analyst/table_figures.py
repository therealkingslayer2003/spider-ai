"""What a labelled table says without printing it in the cell.

A filing prints "%" in a column's heading, or once at its top, and leaves the numbers
below bare. It also prints two years side by side and leaves the change to the reader.
Both can be read safely only from labelled rows, where each number has its heading.
"""

import re
from dataclasses import dataclass

from app.agents.asset_thesis.rag.table_labels import read_labelled_row

# "Percent to Sales", "% of revenue", but not "5.25% Notes due 2030".
_PERCENT_NAMED = re.compile(r"(?<!\d)(?<!\d\s)(?:%|percent)", re.IGNORECASE)
_CHANGE_NAMED = re.compile(
    r"change|increase|decrease|variance|growth|\bvs\b", re.IGNORECASE
)
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_MONTHS = (
    "january february march april may june july august september october november "
    "december"
).split()
_MONTH = re.compile(rf"\b(?:{'|'.join(_MONTHS)})\b", re.IGNORECASE)
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_QUARTER = re.compile(r"\bQ([1-4])\b")
# "June 30, 2024 (Unaudited)" beside "December 31, 2023" is no other kind of column.
_AUDITED = re.compile(r"\b(?:un)?audited\b", re.IGNORECASE)
_LENGTHS = {
    "a quarter": re.compile(
        r"\bquarter(?:ly)?\b|\bQ[1-4]\b|\bthree[- ]months?\b", re.IGNORECASE
    ),
    "six months": re.compile(r"\bsix[- ]months?\b|\bfirst half\b", re.IGNORECASE),
    "nine months": re.compile(r"\bnine[- ]months?\b", re.IGNORECASE),
    "a year": re.compile(
        r"\bfull[- ]year\b|\byears? ended\b|\btwelve months\b|\bannual\b",
        re.IGNORECASE,
    ),
}


@dataclass(frozen=True)
class TableCell:
    row: str
    label: str
    text: str
    percent: bool


@dataclass(frozen=True)
class RowChange:
    """How far one row moved between two periods of the same length."""

    row: str
    old: float
    new: float
    years: tuple[str, str]
    lengths: frozenset[str]

    @property
    def amount(self) -> float:
        return round(abs(self.new - self.old), 6)

    @property
    def fell(self) -> bool | None:
        """A smaller loss is a rise or a fall, depending on how one puts it."""
        return self.new < self.old if min(self.old, self.new) >= 0 else None


def table_cells(source: str) -> tuple[list[list[TableCell]], str]:
    """The labelled rows of a passage, and its other lines."""
    rows = []
    prose = []
    for line in source.split("\n"):
        row = read_labelled_row(line)
        if row is None:
            prose.append(line)
        else:
            rows.append(row)
    percent_columns = _percent_columns(
        [(cell.label, cell.text) for row in rows for cell in row.cells]
    )
    return [
        [
            TableCell(
                row.name,
                cell.label,
                cell.text,
                "%" in cell.text
                or "$" not in cell.text
                and (
                    cell.label in percent_columns
                    or _names_percent(row.name)
                    or _names_percent(cell.label)
                ),
            )
            for cell in row.cells
        ]
        for row in rows
    ], "\n".join(prose)


def _names_percent(heading: str) -> bool:
    """Years are left out first: "2025 Percent to Sales" is no rate of 2025 percent."""
    return _PERCENT_NAMED.search(_YEAR.sub("", heading)) is not None


def _percent_columns(cells: list[tuple[str, str]]) -> set[str]:
    """Change columns that print "%" on their first number only: "8%", "9", "3"."""
    first: dict[str, str] = {}
    amounts = set()
    for label, text in cells:
        if _NUMBER.search(text):
            first.setdefault(label, text)
        if "$" in text:
            amounts.add(label)
    return {
        label
        for label, text in first.items()
        if "%" in text and label not in amounts and _CHANGE_NAMED.search(label)
    }


def table_percentages(source: str) -> list[float]:
    """Percentages of labelled tables, with or without a printed sign."""
    return [
        float(number.replace(",", ""))
        for row in table_cells(source)[0]
        for cell in row
        if cell.percent
        for number in _NUMBER.findall(cell.text)
    ]


def row_changes(source: str) -> list[RowChange]:
    """Differences between two periods of one row, worked out here, not by a model."""
    changes = []
    for row in table_cells(source)[0]:
        amounts = [
            (when, _kind(cell.label), value)
            for cell in row
            if not cell.percent
            and (when := _when(cell.label)) is not None
            and (value := _amount(cell.text)) is not None
        ]
        for i, (one, kind, first) in enumerate(amounts):
            for other, other_kind, second in amounts[i + 1 :]:
                if kind != other_kind or one == other:
                    continue
                (early, old), (late, new) = sorted([(one, first), (other, second)])
                years = (str(early[0]), str(late[0]))
                changes.append(
                    RowChange(row[0].row, old, new, years, period_lengths(kind))
                )
    return changes


def period_lengths(text: str) -> frozenset[str]:
    """How long a period the words speak of, when they say so."""
    return frozenset(name for name, words in _LENGTHS.items() if words.search(text))


def percent_change(old: float, new: float) -> float | None:
    """None from or to a loss: a percentage of that says nothing."""
    return 100 * abs(new - old) / old if old > 0 and new >= 0 else None


def _when(label: str) -> tuple[int, int, int] | None:
    years = _YEAR.findall(label)
    if len(years) != 1 or _CHANGE_NAMED.search(label):
        return None
    month = _MONTH.search(label)
    quarter = _QUARTER.search(label)
    return (
        int(years[0]),
        _MONTHS.index(month[0].lower()) if month else 0,
        int(quarter[1]) if quarter else 0,
    )


def _kind(label: str) -> str:
    """The heading without its date: "Three Months Ended" is no "Nine Months Ended"."""
    label = _AUDITED.sub(" ", _MONTH.sub(" ", label))
    return " ".join(re.findall(r"[a-z]+", label.lower()))


def _amount(text: str) -> float | None:
    numbers = _NUMBER.findall(text)
    if len(numbers) != 1:
        return None
    value = float(numbers[0].replace(",", ""))
    return -value if re.match(r"\s*\$?\s*[-–—(]", text) else value
