"""Read single facts from an SEC Company Facts payload, with citations.

Shared by the normalizers: they choose concepts and periods, the reader parses
rows, keeps only filings the caller allows, and records what was cited.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from app.domain.schemas.asset_thesis import CompanyFactEvidence
from app.market_data.sec_edgar_provider import archive_base


@dataclass(frozen=True)
class SecFact:
    taxonomy: str
    concept: str
    unit: str
    start: date | None
    end: date
    value: float
    accession: str
    filed: date
    form: str

    @property
    def days(self) -> int | None:
        return None if self.start is None else (self.end - self.start).days + 1


class CompanyFactReader:
    def __init__(
        self,
        facts: dict[str, Any],
        *,
        cik: str,
        retrieved_at: datetime,
        allowed: Callable[[str, date], bool],
    ) -> None:
        self._facts = facts
        self._cik = cik
        self._retrieved_at = retrieved_at
        self._allowed = allowed
        self._cited: dict[str, CompanyFactEvidence] = {}

    def facts(self, taxonomy: str, concept: str, unit: str) -> list[SecFact]:
        rows = (
            self._facts.get(taxonomy, {})
            .get(concept, {})
            .get("units", {})
            .get(unit, [])
        )
        parsed: list[SecFact] = []
        for row in rows:
            try:
                fact = SecFact(
                    taxonomy=taxonomy,
                    concept=concept,
                    unit=unit,
                    start=date.fromisoformat(row["start"])
                    if row.get("start")
                    else None,
                    end=date.fromisoformat(row["end"]),
                    value=float(row["val"]),
                    accession=str(row["accn"]),
                    filed=date.fromisoformat(row["filed"]),
                    form=str(row.get("form", "")),
                )
            except (KeyError, TypeError, ValueError):
                continue
            if self._allowed(fact.accession, fact.filed):
                parsed.append(fact)
        return parsed

    def evidence(self) -> list[CompanyFactEvidence]:
        return list(self._cited.values())

    def cite(self, fact: SecFact) -> CompanyFactEvidence:
        evidence_id = (
            f"sec-fact:{self._cik}:{fact.taxonomy}:{fact.concept}:{fact.unit}:"
            f"{fact.start.isoformat() if fact.start else 'instant'}:"
            f"{fact.end.isoformat()}:{fact.accession}"
        )
        record = self._cited.get(evidence_id)
        if record is None:
            record = CompanyFactEvidence(
                evidence_id=evidence_id,
                url=f"{archive_base(self._cik, fact.accession)}/",
                retrieved_at=self._retrieved_at,
                accession_number=fact.accession,
                filed_on=fact.filed,
                taxonomy=fact.taxonomy,
                concept=fact.concept,
                unit=fact.unit,
                period_start=fact.start,
                period_end=fact.end,
                value=fact.value,
            )
            self._cited[evidence_id] = record
        return record


def latest_filed(facts: list[SecFact]) -> SecFact:
    return max(facts, key=lambda fact: (fact.filed, fact.accession))
