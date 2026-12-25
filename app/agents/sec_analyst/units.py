"""The unit of a filing's tables, read from the rest of the filing.

"(in thousands)" is often printed above a table and ends up in another passage, so a
passage with "183,607" cannot say whether that is thousands or millions. A filing keeps
to one unit, so the one it states nearly every time is given to its other tables.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable

from app.domain.schemas.thesis_rag import FilingChunk

_STATED = re.compile(
    r"\((?:[^()]{0,40}\s)?in (thousands|millions|billions)\b", re.IGNORECASE
)
_MIN_SHARE = 0.8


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
