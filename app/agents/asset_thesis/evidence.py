"""Per-prompt evidence labels and their translation to stable Thesis evidence.

A small model cites short labels (``E1`` for filing excerpts, ``F1`` for Company
Facts, ``P1`` for market data and calendars). Labels are scoped to one prompt;
only stable ``ThesisEvidence`` IDs leave a subgraph.
"""

import re
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.agents.asset_thesis.claim_text import clean_text
from app.domain.schemas.asset_thesis import (
    CompanyFactEvidence,
    FilingEvidence,
    MarketPriceEvidence,
    Text,
    ThesisEvidence,
    referenced_evidence_ids,
)
from app.domain.schemas.thesis_rag import FilingEvidenceExcerpt, FilingPackedContext

_EXCERPT_PREVIEW_CHARS = 500
_LABEL_SHAPE = re.compile(r"[A-Z]\d+")


def filing_evidence_id(chunk_id: str) -> str:
    return f"sec-chunk:{chunk_id}"


def filing_evidence(
    excerpt: FilingEvidenceExcerpt, *, retrieved_at: datetime
) -> FilingEvidence:
    """Stable record for one indexed filing chunk.

    ``retrieved_at`` is the research ``as_of``: the corpus is fixed for the run,
    and a deterministic value lets parallel branches cite the same record.
    """
    source = excerpt.source
    return FilingEvidence(
        evidence_id=filing_evidence_id(excerpt.chunk_id),
        url=str(source.source_url),
        retrieved_at=retrieved_at,
        form=source.form,
        accession_number=source.accession_number,
        filed_on=source.published_at.date(),
        passage_locator=source.source_locator,
        excerpt=excerpt.text[:_EXCERPT_PREVIEW_CHARS],
        exhibit=source.exhibit_type,
    )


class PromptEvidence:
    """Label → evidence registry for one prompt."""

    def __init__(self) -> None:
        self._records: dict[str, ThesisEvidence] = {}
        self._counters = {"E": 0, "F": 0, "P": 0, "X": 0}

    @classmethod
    def from_packed_context(
        cls, context: FilingPackedContext, *, retrieved_at: datetime
    ) -> "PromptEvidence":
        """Reuse the packer's E labels so the prompt text and registry agree."""
        registry = cls()
        for label, excerpt in context.citations.items():
            registry._register(
                label, filing_evidence(excerpt, retrieved_at=retrieved_at)
            )
            registry._counters["E"] = max(registry._counters["E"], int(label[1:]))
        return registry

    def add_company_facts(self, facts: Iterable[CompanyFactEvidence]) -> dict[str, str]:
        """Assign F labels; returns evidence ID → label."""
        return {fact.evidence_id: self._add("F", fact) for fact in facts}

    def add_market_data(self, records: Iterable[MarketPriceEvidence]) -> dict[str, str]:
        """Assign P labels; returns evidence ID → label."""
        return {record.evidence_id: self._add("P", record) for record in records}

    def add_records(self, records: Iterable[ThesisEvidence]) -> dict[str, str]:
        """Assign labels by kind (filing E, fact F, price P, expectations X)."""
        prefixes = {
            "filing": "E",
            "company_fact": "F",
            "market_price": "P",
            "market_calendar": "P",
            "market_expectations": "X",
        }
        return {
            record.evidence_id: self._add(prefixes[record.kind], record)
            for record in records
        }

    @property
    def labels(self) -> list[str]:
        return list(self._records)

    def unknown_labels(self, draft: BaseModel) -> set[str]:
        """Invented labels; words such as "computed by code" are only removed."""
        return {
            label
            for label in referenced_evidence_ids(draft) - set(self._records)
            if _LABEL_SHAPE.fullmatch(label.strip())
        }

    def resolve[T: BaseModel](
        self, draft: T
    ) -> tuple[T, list[ThesisEvidence], list[str]]:
        """Rewrite labels to stable IDs.

        Returns the rewritten draft, the cited records, and notes for labels that
        were not supplied. Unknown labels are removed rather than kept as
        dangling IDs; section code decides whether the item survives without
        them.
        """
        notes: list[str] = []
        rewritten = self._rewrite(draft, notes)
        cited_ids = referenced_evidence_ids(rewritten)
        cited = [
            record
            for record in self._records.values()
            if record.evidence_id in cited_ids
        ]
        return rewritten, cited, notes

    def _add(self, prefix: str, record: ThesisEvidence) -> str:
        for label, existing in self._records.items():
            if existing.evidence_id == record.evidence_id:
                return label
        self._counters[prefix] += 1
        label = f"{prefix}{self._counters[prefix]}"
        self._register(label, record)
        return label

    def _register(self, label: str, record: ThesisEvidence) -> None:
        if label in self._records:
            raise ValueError(f"Evidence label {label} is already registered.")
        self._records[label] = record

    def _rewrite(self, value: Any, notes: list[str]) -> Any:
        if isinstance(value, BaseModel):
            update: dict[str, Any] = {}
            in_text: list[str] = []
            for name, info in type(value).model_fields.items():
                current = getattr(value, name)
                if name == "evidence_ids":
                    continue
                if isinstance(current, str) and _is_prose(info.annotation):
                    update[name], labels = clean_text(current)
                    in_text += labels
                else:
                    update[name] = self._rewrite(current, notes)
            cited = getattr(value, "evidence_ids", None)
            if isinstance(cited, list):
                # A label written only inside the text is still a citation.
                known = [label for label in in_text if label in self._records]
                update["evidence_ids"] = self._map_labels([*cited, *known], notes)
            return value.model_copy(update=update)
        if isinstance(value, list):
            return [self._rewrite(item, notes) for item in value]
        return value

    def _map_labels(self, labels: Sequence[str], notes: list[str]) -> list[str]:
        mapped: list[str] = []
        for label in labels:
            record = self._records.get(label.strip())
            if record is None:
                note = f"removed citation to unsupplied evidence label {label}"
                if note not in notes:
                    notes.append(note)
                continue
            if record.evidence_id not in mapped:
                mapped.append(record.evidence_id)
        return mapped


def _is_prose(annotation: object) -> bool:
    """Free text, not an enum value such as a consensus item ID."""
    return annotation is str or annotation == str | None or annotation == Text | None
