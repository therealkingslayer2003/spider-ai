"""Append-only storage for normalized source data (market data, Company Facts)."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select

from app.infrastructure.db.database import Database
from app.infrastructure.db.models import SourceDataRecordModel

SourceDataKind = Literal[
    "quote", "daily_history", "earnings_date", "company_facts", "market_expectations"
]


@dataclass(frozen=True)
class SourceDataRecord:
    asset: str
    issuer_cik: str | None
    source: str
    kind: SourceDataKind
    observed_at: datetime
    retrieved_at: datetime
    payload_version: str
    source_version: str | None
    payload: dict[str, Any]


class SourceDataRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def append(self, record: SourceDataRecord) -> None:
        await self._database.initialize()
        async with self._database.session_factory() as session, session.begin():
            session.add(
                SourceDataRecordModel(
                    asset=record.asset,
                    issuer_cik=record.issuer_cik,
                    source=record.source,
                    kind=record.kind,
                    observed_at_utc=_utc(record.observed_at),
                    retrieved_at_utc=_utc(record.retrieved_at),
                    payload_version=record.payload_version,
                    source_version=record.source_version,
                    payload_json=json.dumps(record.payload, sort_keys=True),
                )
            )

    async def newest(
        self,
        *,
        asset: str,
        kind: SourceDataKind,
        source: str,
        payload_version: str,
        observed_at_most: datetime | None = None,
        source_version: str | None = None,
        limit: int = 5,
    ) -> list[SourceDataRecord]:
        """Newest-first candidates; the caller applies its freshness rule."""
        await self._database.initialize()
        query = (
            select(SourceDataRecordModel)
            .where(
                SourceDataRecordModel.asset == asset,
                SourceDataRecordModel.kind == kind,
                SourceDataRecordModel.source == source,
                SourceDataRecordModel.payload_version == payload_version,
            )
            .order_by(
                SourceDataRecordModel.observed_at_utc.desc(),
                SourceDataRecordModel.id.desc(),
            )
            .limit(limit)
        )
        if source_version is not None:
            query = query.where(SourceDataRecordModel.source_version == source_version)
        if observed_at_most is not None:
            query = query.where(
                SourceDataRecordModel.observed_at_utc <= _utc(observed_at_most)
            )
        async with self._database.session_factory() as session:
            rows = (await session.execute(query)).scalars().all()
        return [_record(row) for row in rows]


def _utc(value: datetime) -> str:
    if value.utcoffset() is None:
        raise ValueError("Source data timestamps must be timezone-aware.")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _record(row: SourceDataRecordModel) -> SourceDataRecord:
    return SourceDataRecord(
        asset=row.asset,
        issuer_cik=row.issuer_cik,
        source=row.source,
        kind=row.kind,  # type: ignore[arg-type]
        observed_at=datetime.fromisoformat(row.observed_at_utc),
        retrieved_at=datetime.fromisoformat(row.retrieved_at_utc),
        payload_version=row.payload_version,
        source_version=row.source_version,
        payload=json.loads(row.payload_json),
    )
