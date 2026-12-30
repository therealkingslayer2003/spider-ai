"""Numbered references shared by every step of one thesis.

``F`` figures are sentences written by code from SEC or provider data. ``E``
passages are excerpts of filings. A number keeps its meaning for the whole run,
so a later step can cite what an earlier step found, and the reader can look up
every number in the finished thesis.
"""

from collections.abc import Iterable
from typing import Literal

from app.domain.schemas.asset_thesis import ThesisEvidence
from app.domain.schemas.economic_thesis import Reference
from app.workflows.asset_thesis.economic.filings import Passage


class ReferenceBook:
    def __init__(self) -> None:
        self._items: dict[str, Reference] = {}
        self._sources: dict[str, ThesisEvidence] = {}
        self._passages: dict[tuple[str, str], str] = {}
        self._counts = {"F": 0, "E": 0}

    def figure(self, text: str, sources: Iterable[ThesisEvidence]) -> str:
        return self._add("F", "figure", text, None, sources)

    def passage(self, passage: Passage) -> str:
        key = (passage.evidence.evidence_id, passage.text)
        if key not in self._passages:
            where = passage.evidence.form
            if passage.evidence.exhibit:
                where = f"results letter, {passage.evidence.exhibit}"
            self._passages[key] = self._add(
                "E",
                "passage",
                passage.text,
                f"{where}, filed {passage.evidence.filed_on}",
                [passage.evidence],
            )
        return self._passages[key]

    def get(self, ref: str) -> Reference | None:
        return self._items.get(ref)

    def text(self, refs: Iterable[str]) -> str:
        return "\n".join(self._items[r].text for r in refs if r in self._items)

    def sources(self, refs: Iterable[str]) -> list[ThesisEvidence]:
        return self.cited(refs)[1]

    def cited(
        self, refs: Iterable[str]
    ) -> tuple[list[Reference], list[ThesisEvidence]]:
        """The cited references in number order, and the sources behind them."""
        wanted = set(refs)
        items = [item for ref, item in self._items.items() if ref in wanted]
        ids = dict.fromkeys(e for item in items for e in item.evidence_ids)
        return items, [self._sources[e] for e in ids]

    def _add(
        self,
        prefix: str,
        kind: Literal["figure", "passage"],
        text: str,
        where: str | None,
        sources: Iterable[ThesisEvidence],
    ) -> str:
        self._counts[prefix] += 1
        ref = f"{prefix}{self._counts[prefix]}"
        records = list(sources)
        for record in records:
            self._sources.setdefault(record.evidence_id, record)
        self._items[ref] = Reference(
            id=ref,
            kind=kind,
            text=text,
            where=where,
            evidence_ids=list(dict.fromkeys(r.evidence_id for r in records)),
        )
        return ref
