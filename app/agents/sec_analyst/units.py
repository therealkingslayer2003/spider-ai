"""The unit of a filing's tables, and of the amounts copied from them.

"(in thousands)" is often printed above a table and ends up in another passage, so a
passage with "183,607" cannot say whether that is thousands or millions. A filing keeps
to one unit, so the one it states nearly every time is given to its other tables.

A model copies "$3,142,308" and forgets the "(In thousands)", or guesses it. Where the
cited table states its unit, code writes it, also over a wrong one.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence

from app.agents.sec_analyst.table_figures import table_cells
from app.domain.schemas.thesis_rag import FilingChunk

_STATED = re.compile(
    r"\((?:[^()]{0,40}\s)?in (thousands|millions|billions)\b", re.IGNORECASE
)
_MIN_SHARE = 0.8
# "$3,142,308", also with a unit the model guessed: "(in millions)" or "million".
_COPIED = re.compile(
    r"\$\s?(\d{1,3}(?:,\d{3})++)(?!\.?\d)"
    r"(?:\s?\(in (?:thousands|millions|billions)\)"
    r"|[\s-]?(?:thousand|million|billion|trillion|[KMBT])\b)?",
    re.IGNORECASE,
)


def stated_units(text: str) -> list[str]:
    return [unit.lower() for unit in _STATED.findall(text)]


def table_units(chunks: Iterable[FilingChunk]) -> dict[str, str]:
    """Document ID to unit, only for documents that clearly use one."""
    found: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for chunk in chunks:
        found[chunk.document.document_id].update(stated_units(chunk.text))
    units = {}
    for document_id, counts in found.items():
        if counts and counts.most_common(1)[0][1] >= _MIN_SHARE * counts.total():
            units[document_id] = counts.most_common(1)[0][0]
    return units


def with_units(text: str, sources: Sequence[str]) -> str:
    """Write the unit of the cited table after an amount copied from it.

    Only for digits every cited table prints in one unit, so a guess is safely replaced:
    "$1,688,345 million" from a table in thousands is $1.7 billion, not trillions."""

    def add(match: re.Match[str]) -> str:
        unit = _unit_of(match[1], sources)
        return f"${match[1]} {unit.removesuffix('s')}" if unit else match[0]

    return _COPIED.sub(add, text)


def _unit_of(digits: str, sources: Sequence[str]) -> str:
    """The one unit all tables printing the number state; none if a sentence has it."""
    printed = re.compile(rf"(?<![\d,.]){digits}(?![\d,]*\d|\.\d)")
    found = set()
    for source in sources:
        if not printed.search(source):
            continue
        other = table_cells(source)[1]
        if any(printed.search(x) and " | " not in x for x in other.split("\n")):
            return ""
        stated = set(stated_units(source))
        if len(stated) != 1:
            return ""
        found |= stated
    return found.pop() if len(found) == 1 else ""
