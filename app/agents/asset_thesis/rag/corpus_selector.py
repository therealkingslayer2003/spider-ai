"""Automatic Thesis corpus selection: which SEC documents a run indexes.

Selection follows the fixed research boundary: the latest 10-K, the latest
10-Q filed after it, and 8-Ks (with HTML exhibits) from the 90 days before
``as_of``. Indexing reuses the explicit-document ingestion service. Corpus IDs
exclude the research ``as_of``, so a later run that selects the same document
versions reuses the ready corpus instead of embedding again.
"""

import logging
import re
from datetime import date, datetime
from typing import Any, cast
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, HttpUrl

from app.agents.asset_thesis.rag.identity import make_document_id
from app.agents.asset_thesis.rag.services import SecFilingIngestionService
from app.domain.schemas.thesis_rag import (
    FilingCorpusManifest,
    FilingDocument,
    FilingForm,
)
from app.market_data.sec_edgar_provider import (
    SecEdgarClient,
    SecSourceNotFoundError,
    archive_base,
    select_filings,
)

logger = logging.getLogger(__name__)
_EASTERN = ZoneInfo("America/New_York")
# Matches ex99-1, ex991, exhibit99.1, and names such as ...-exx991xearnings.htm.
_EXHIBIT = re.compile(r"ex(?:hibit)?[-_ x]?(\d+)(?:[._-](\d+))?", re.IGNORECASE)
_HTML_SUFFIXES = (".htm", ".html")


class CorpusSelection(BaseModel):
    """What was selected, indexed, and why anything was left out."""

    latest_10k: str | None = None
    subsequent_10q: str | None = None
    recent_8k: list[str] = Field(default_factory=list)
    exhibits: int = 0
    gaps: list[str] = Field(default_factory=list)
    manifest: FilingCorpusManifest | None = None


class SecFilingCorpusSelector:
    def __init__(
        self, client: SecEdgarClient, ingestion: SecFilingIngestionService
    ) -> None:
        self._client = client
        self._ingestion = ingestion

    async def prepare(
        self,
        *,
        asset: str,
        cik: str,
        as_of: datetime,
        filings: list[dict[str, Any]],
    ) -> CorpusSelection:
        """Select, fetch, and index; ``filings`` are already as_of-filtered."""
        selected = select_filings(filings, as_of)
        selection = CorpusSelection()
        rows: list[dict[str, Any]] = []
        if selected["latest_10k"] is not None:
            selection.latest_10k = selected["latest_10k"]["accessionNumber"]
            rows.append(selected["latest_10k"])
        else:
            selection.gaps.append("No 10-K is available by as_of.")
        if selected["subsequent_10q"] is not None:
            selection.subsequent_10q = selected["subsequent_10q"]["accessionNumber"]
            rows.append(selected["subsequent_10q"])
        selection.recent_8k = [row["accessionNumber"] for row in selected["recent_8k"]]
        rows.extend(selected["recent_8k"])

        documents: list[tuple[FilingDocument, bytes]] = []
        for row in rows:
            documents.extend(await self._documents(cik, row, selection))
        if not documents:
            selection.gaps.append("No SEC filing documents could be indexed.")
            return selection
        selection.manifest = await self._ingestion.ingest_documents(
            asset=asset, as_of=as_of, documents=documents
        )
        return selection

    async def _documents(
        self, cik: str, row: dict[str, Any], selection: CorpusSelection
    ) -> list[tuple[FilingDocument, bytes]]:
        accession = str(row["accessionNumber"])
        form = cast(FilingForm, row["form"])
        base = archive_base(cik, accession)
        primary = str(row.get("primaryDocument") or "")
        targets: list[tuple[str, str | None]] = []
        if primary.lower().endswith(_HTML_SUFFIXES):
            targets.append((f"{base}/{primary}", None))
        else:
            selection.gaps.append(f"{form} {accession} has no HTML primary document.")
        if form == "8-K":
            for url in await self._client.html_exhibits(cik, accession):
                targets.append((url, _exhibit_type(url.rsplit("/", 1)[-1])))

        documents: list[tuple[FilingDocument, bytes]] = []
        for url, exhibit in targets:
            filename = url.rsplit("/", 1)[-1]
            try:
                raw = await self._client.document(url)
            except SecSourceNotFoundError:
                selection.gaps.append(f"{form} {accession}: {filename} was not found.")
                continue
            documents.append(
                (
                    FilingDocument(
                        document_id=make_document_id(cik, accession, filename),
                        issuer_cik=cik,
                        accession_number=accession,
                        filename=filename,
                        form=form,
                        exhibit_type=exhibit,
                        source_url=HttpUrl(url),
                        published_at=_accepted_at(row),
                        report_period_end=_optional_date(row.get("reportDate")),
                    ),
                    raw,
                )
            )
            if exhibit is not None:
                selection.exhibits += 1
        return documents


def _accepted_at(row: dict[str, Any]) -> datetime:
    accepted = row.get("acceptanceDateTime")
    if accepted:
        moment = datetime.fromisoformat(str(accepted).replace("Z", "+00:00"))
        return moment if moment.tzinfo else moment.replace(tzinfo=_EASTERN)
    # Without an acceptance time, the filing is known only from its filing date.
    filed = date.fromisoformat(row["filingDate"])
    return datetime(filed.year, filed.month, filed.day, tzinfo=_EASTERN)


def _optional_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def _exhibit_type(filename: str) -> str | None:
    match = _EXHIBIT.search(filename)
    if match is None:
        return None
    major, minor = match.groups()
    if minor:
        return f"EX-{int(major)}.{int(minor)}"
    # Unseparated names such as ex991 or ex101: 8-K exhibits are mostly 99.x
    # (press releases) and 10.x (material contracts).
    for prefix in ("99", "10"):
        if len(major) > len(prefix) and major.startswith(prefix):
            return f"EX-{prefix}.{int(major[len(prefix) :])}"
    return f"EX-{int(major)}"
