"""SQL persistence for reusable SEC document versions and corpus selections."""

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.asset_thesis.rag.identity import (
    corpus_published_through,
    make_chunk_id,
    make_corpus_id,
    make_document_id,
)
from app.domain.schemas.thesis_rag import (
    FilingChunk,
    FilingCorpusCleanup,
    FilingCorpusManifest,
    FilingCorpusVersion,
    FilingDocument,
    FilingDocumentVersion,
)
from app.infrastructure.db.database import Database
from app.infrastructure.db.models import (
    FilingChunkContextModel,
    FilingChunkModel,
    FilingCorpusChunkModel,
    FilingCorpusDocumentModel,
    FilingCorpusModel,
    FilingDocumentModel,
)


class SqlFilingMetadataRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def upsert_document(self, document: FilingDocument) -> None:
        if document.document_id != make_document_id(
            document.issuer_cik, document.accession_number, document.filename
        ):
            raise ValueError("Filing document ID does not match its SEC identity")
        if document.content_sha256 is None or document.raw_file_ref is None:
            raise ValueError("Persisted filing documents require a raw file and hash")
        await self._database.initialize()
        async with self._database.session_factory() as session, session.begin():
            key = (document.document_id, document.content_sha256)
            existing = await session.get(FilingDocumentModel, key)
            if existing is not None:
                stored = FilingDocument.model_validate_json(existing.document_json)
                same_type = {"exhibit_type": document.exhibit_type}
                if stored.model_copy(update=same_type) != document:
                    raise ValueError(
                        "Conflicting SEC document metadata for the same version"
                    )
                # Earlier versions guessed the type from the filename; the type
                # the SEC lists replaces that guess. Chunks only refer to the ID.
                if document.exhibit_type not in (None, stored.exhibit_type):
                    existing.document_json = document.model_dump_json()
                return
            session.add(
                FilingDocumentModel(
                    document_id=document.document_id,
                    content_sha256=document.content_sha256,
                    issuer_cik=document.issuer_cik,
                    accession_number=document.accession_number,
                    filename=document.filename,
                    published_at_utc=document.published_at.astimezone(UTC).isoformat(
                        timespec="microseconds"
                    ),
                    document_json=document.model_dump_json(),
                )
            )

    async def upsert_chunks(self, chunks: Sequence[FilingChunk]) -> None:
        unique: dict[str, FilingChunk] = {}
        for chunk in chunks:
            expected = make_chunk_id(
                chunk.document,
                parser_version=chunk.parser_version,
                splitter_version=chunk.splitter_version,
                position=chunk.position,
                source_locator=chunk.source_locator,
                text=chunk.text,
            )
            if chunk.chunk_id != expected:
                raise ValueError(
                    "Filing chunk ID does not match its content and versions"
                )
            # Contexts are saved on their own, per context version.
            chunk = chunk.model_copy(update={"context": ""})
            if chunk.chunk_id in unique and unique[chunk.chunk_id] != chunk:
                raise ValueError("Conflicting filing chunks share an ID")
            unique[chunk.chunk_id] = chunk
        await self._database.initialize()
        async with self._database.session_factory() as session, session.begin():
            for chunk in unique.values():
                existing = await session.get(FilingChunkModel, chunk.chunk_id)
                if existing is not None:
                    if self._chunk_from_row(existing) != chunk:
                        raise ValueError(
                            "Conflicting filing chunk metadata for the same ID"
                        )
                    continue
                session.add(
                    FilingChunkModel(
                        chunk_id=chunk.chunk_id,
                        document_id=chunk.document.document_id,
                        content_sha256=chunk.document.content_sha256,
                        parser_version=chunk.parser_version,
                        splitter_version=chunk.splitter_version,
                        text=chunk.text,
                        token_count=chunk.token_count,
                        chunk_json=chunk.model_dump_json(
                            exclude={"text", "token_count"}
                        ),
                    )
                )

    async def get_contexts(
        self, chunk_ids: Sequence[str], context_version: str
    ) -> dict[str, str]:
        await self._database.initialize()
        found: dict[str, str] = {}
        async with self._database.session_factory() as session:
            for start in range(0, len(chunk_ids), 500):
                rows = await session.execute(
                    select(
                        FilingChunkContextModel.chunk_id,
                        FilingChunkContextModel.context,
                    ).where(
                        FilingChunkContextModel.context_version == context_version,
                        FilingChunkContextModel.chunk_id.in_(
                            chunk_ids[start : start + 500]
                        ),
                    )
                )
                found.update((chunk_id, context) for chunk_id, context in rows)
        return found

    async def save_contexts(
        self, contexts: Mapping[str, str], context_version: str
    ) -> None:
        """Save new contexts; one already saved keeps its first wording."""
        if not contexts:
            return
        await self._database.initialize()
        async with self._database.session_factory() as session, session.begin():
            await session.execute(
                insert(FilingChunkContextModel).on_conflict_do_nothing(),
                [
                    {
                        "chunk_id": chunk_id,
                        "context_version": context_version,
                        "context": context,
                    }
                    for chunk_id, context in contexts.items()
                ],
            )

    async def save_manifest(self, manifest: FilingCorpusManifest) -> None:
        if manifest.status == "ready":
            raise ValueError("Only mark_ready may publish a filing corpus")
        if manifest.index_version is None:
            raise ValueError("Persisted filing corpus requires an index version")
        if not manifest.documents or len(
            set((item.document_id, item.content_sha256) for item in manifest.documents)
        ) != len(manifest.documents):
            raise ValueError("A filing corpus needs distinct document versions")
        if manifest.corpus_id != make_corpus_id(
            asset=manifest.asset,
            issuer_cik=manifest.issuer_cik,
            documents=manifest.documents,
            index_version=manifest.index_version,
        ):
            raise ValueError("Filing corpus ID does not match its selection")
        await self._database.initialize()
        async with self._database.session_factory() as session, session.begin():
            published: list[datetime] = []
            for version in manifest.documents:
                document = await session.get(
                    FilingDocumentModel,
                    (version.document_id, version.content_sha256),
                )
                if document is None:
                    raise ValueError("Corpus references an unstored SEC document")
                if document.issuer_cik != manifest.issuer_cik:
                    raise ValueError("Corpus document belongs to another issuer")
                published.append(datetime.fromisoformat(document.published_at_utc))
            # The corpus as_of is derived from its content so that runs with
            # different research cutoffs can share one corpus.
            if corpus_published_through(published) != manifest.as_of:
                raise ValueError(
                    "Corpus as_of must be the latest publication time of its documents"
                )

            existing = await self._load_manifest(session, manifest.corpus_id)
            if existing is not None:
                if (
                    existing.asset != manifest.asset
                    or existing.issuer_cik != manifest.issuer_cik
                    or existing.as_of != manifest.as_of
                    or existing.documents != manifest.documents
                ):
                    raise ValueError("Corpus ID already belongs to another selection")
                if existing.index_version != manifest.index_version:
                    raise ValueError("Corpus ID already has another index version")
                if existing.status == "ready":
                    raise ValueError("A ready corpus cannot be reset or reindexed")
                if existing.status == "indexing" and manifest.status == "selected":
                    raise ValueError("A corpus cannot regress to selected")
                stored = await session.get(FilingCorpusModel, manifest.corpus_id)
                assert stored is not None
                stored.index_version = manifest.index_version
                stored.status = manifest.status
                return

            session.add(
                FilingCorpusModel(
                    corpus_id=manifest.corpus_id,
                    asset=manifest.asset,
                    issuer_cik=manifest.issuer_cik,
                    as_of_utc=manifest.as_of.astimezone(UTC).isoformat(
                        timespec="microseconds"
                    ),
                    index_version=manifest.index_version,
                    status=manifest.status,
                )
            )
            await session.flush()
            for position, version in enumerate(manifest.documents):
                session.add(
                    FilingCorpusDocumentModel(
                        corpus_id=manifest.corpus_id,
                        document_id=version.document_id,
                        content_sha256=version.content_sha256,
                        position=position,
                    )
                )

    async def get_manifest(self, corpus_id: str) -> FilingCorpusManifest | None:
        await self._database.initialize()
        async with self._database.session_factory() as session:
            return await self._load_manifest(session, corpus_id)

    async def get_ready_manifest(self, corpus_id: str) -> FilingCorpusManifest | None:
        manifest = await self.get_manifest(corpus_id)
        return manifest if manifest is not None and manifest.status == "ready" else None

    async def get_indexed_chunk_ids(self, corpus_id: str) -> list[str]:
        await self._database.initialize()
        async with self._database.session_factory() as session:
            return list(
                (
                    await session.scalars(
                        select(FilingCorpusChunkModel.chunk_id).where(
                            FilingCorpusChunkModel.corpus_id == corpus_id
                        )
                    )
                ).all()
            )

    async def get_processing_versions(self, corpus_id: str) -> tuple[str, str] | None:
        """Read index processing identity without loading chunk plaintext."""
        await self._database.initialize()
        async with self._database.session_factory() as session:
            row = (
                await session.execute(
                    select(
                        FilingChunkModel.parser_version,
                        FilingChunkModel.splitter_version,
                    )
                    .join(FilingCorpusChunkModel)
                    .where(FilingCorpusChunkModel.corpus_id == corpus_id)
                    .limit(1)
                )
            ).first()
            return (row[0], row[1]) if row else None

    async def mark_ready(
        self, corpus_id: str, chunk_ids: Sequence[str]
    ) -> FilingCorpusManifest:
        expected = set(chunk_ids)
        if not expected or len(expected) != len(chunk_ids):
            raise ValueError("Ready corpus requires distinct indexed chunk IDs")
        await self._database.initialize()
        async with self._database.session_factory() as session, session.begin():
            manifest = await self._load_manifest(session, corpus_id)
            if manifest is None:
                raise ValueError("Filing corpus does not exist")
            if manifest.index_version is None:
                raise ValueError("Cannot publish a corpus without an index version")
            current = set(
                (
                    await session.scalars(
                        select(FilingCorpusChunkModel.chunk_id).where(
                            FilingCorpusChunkModel.corpus_id == corpus_id
                        )
                    )
                ).all()
            )
            if manifest.status == "ready":
                if current != expected:
                    raise ValueError("Ready corpus has a different indexed chunk set")
                return manifest
            if manifest.status != "indexing":
                raise ValueError("Corpus must be indexing before it is ready")
            chunks = (
                await session.scalars(
                    select(FilingChunkModel).where(
                        FilingChunkModel.chunk_id.in_(expected)
                    )
                )
            ).all()
            if len(chunks) != len(expected):
                raise ValueError("Not all indexed chunks have SQL records")
            selected = {
                (item.document_id, item.content_sha256) for item in manifest.documents
            }
            represented = {(item.document_id, item.content_sha256) for item in chunks}
            if represented != selected:
                raise ValueError("Indexed chunks must cover only selected documents")
            processing_versions = {
                (item.parser_version, item.splitter_version) for item in chunks
            }
            if len(processing_versions) != 1:
                raise ValueError("A corpus index must use one chunk processing version")
            for chunk_id in expected:
                session.add(
                    FilingCorpusChunkModel(corpus_id=corpus_id, chunk_id=chunk_id)
                )
            stored = await session.get(FilingCorpusModel, corpus_id)
            assert stored is not None
            stored.status = "ready"
            return manifest.model_copy(update={"status": "ready"})

    async def delete_superseded_corpora(
        self, corpus: FilingCorpusManifest
    ) -> FilingCorpusCleanup:
        """Delete other corpora of the same issuer and exact document versions.

        Such corpora index the same content under another index version or an
        earlier ID scheme, so the ready ``corpus`` replaces them. Document rows
        and raw files stay. Chunks are deleted only when no remaining corpus
        indexes them and no unfinished corpus selects their document.
        """
        await self._database.initialize()
        async with self._database.session_factory() as session, session.begin():
            current = await self._load_manifest(session, corpus.corpus_id)
            if current is None or current.status != "ready":
                raise ValueError("Only a ready corpus can supersede others")
            selected = {
                (item.document_id, item.content_sha256) for item in current.documents
            }
            candidates = (
                await session.scalars(
                    select(FilingCorpusModel.corpus_id).where(
                        FilingCorpusModel.issuer_cik == current.issuer_cik,
                        FilingCorpusModel.corpus_id != current.corpus_id,
                    )
                )
            ).all()
            removed: list[FilingCorpusVersion] = []
            for candidate_id in candidates:
                candidate = await self._load_manifest(session, candidate_id)
                assert candidate is not None and candidate.index_version is not None
                members = {
                    (item.document_id, item.content_sha256)
                    for item in candidate.documents
                }
                if members == selected:
                    removed.append(
                        FilingCorpusVersion(
                            corpus_id=candidate.corpus_id,
                            index_version=candidate.index_version,
                        )
                    )
            if not removed:
                return FilingCorpusCleanup()
            removed_ids = [item.corpus_id for item in removed]
            for model in (FilingCorpusChunkModel, FilingCorpusDocumentModel):
                await session.execute(
                    delete(model).where(model.corpus_id.in_(removed_ids))
                )
            await session.execute(
                delete(FilingCorpusModel).where(
                    FilingCorpusModel.corpus_id.in_(removed_ids)
                )
            )
            await session.flush()

            # Chunks of the shared documents that nothing indexes any more,
            # including leftovers of interrupted builds.
            unfinished = set(
                (
                    await session.execute(
                        select(
                            FilingCorpusDocumentModel.document_id,
                            FilingCorpusDocumentModel.content_sha256,
                        )
                        .join(FilingCorpusModel)
                        .where(FilingCorpusModel.status != "ready")
                    )
                ).all()
            )
            indexed = select(FilingCorpusChunkModel.chunk_id)
            orphaned: list[str] = []
            for document_id, content_sha256 in selected - {
                tuple(row) for row in unfinished
            }:
                orphaned.extend(
                    (
                        await session.scalars(
                            select(FilingChunkModel.chunk_id).where(
                                FilingChunkModel.document_id == document_id,
                                FilingChunkModel.content_sha256 == content_sha256,
                                FilingChunkModel.chunk_id.not_in(indexed),
                            )
                        )
                    ).all()
                )
            for start in range(0, len(orphaned), 500):
                batch = orphaned[start : start + 500]
                for chunk_model in (FilingChunkContextModel, FilingChunkModel):
                    await session.execute(
                        delete(chunk_model).where(chunk_model.chunk_id.in_(batch))
                    )
            return FilingCorpusCleanup(
                removed_corpora=removed, deleted_chunks=len(orphaned)
            )

    async def list_corpus_versions(self) -> list[FilingCorpusVersion]:
        """Every persisted corpus, in any status, with its index version."""
        await self._database.initialize()
        async with self._database.session_factory() as session:
            rows = await session.execute(
                select(FilingCorpusModel.corpus_id, FilingCorpusModel.index_version)
            )
            return [
                FilingCorpusVersion(corpus_id=corpus_id, index_version=index_version)
                for corpus_id, index_version in rows.all()
            ]

    async def get_document(
        self, version: FilingDocumentVersion
    ) -> FilingDocument | None:
        await self._database.initialize()
        async with self._database.session_factory() as session:
            stored = await session.get(
                FilingDocumentModel, (version.document_id, version.content_sha256)
            )
            if stored is None:
                return None
            return FilingDocument.model_validate_json(stored.document_json)

    async def get_chunks(self, chunk_ids: Sequence[str]) -> list[FilingChunk]:
        if not chunk_ids:
            return []
        await self._database.initialize()
        async with self._database.session_factory() as session:
            rows = (
                await session.scalars(
                    select(FilingChunkModel).where(
                        FilingChunkModel.chunk_id.in_(chunk_ids)
                    )
                )
            ).all()
            by_id = {row.chunk_id: self._chunk_from_row(row) for row in rows}
            return [by_id[chunk_id] for chunk_id in chunk_ids if chunk_id in by_id]

    async def get_corpus_chunks(self, corpus_id: str) -> list[FilingChunk]:
        """Load canonical text only for chunks selected by this corpus."""
        await self._database.initialize()
        async with self._database.session_factory() as session:
            rows = (
                await session.scalars(
                    select(FilingChunkModel)
                    .join(FilingCorpusChunkModel)
                    .where(FilingCorpusChunkModel.corpus_id == corpus_id)
                    .order_by(FilingChunkModel.chunk_id)
                )
            ).all()
            return [self._chunk_from_row(row) for row in rows]

    @staticmethod
    def _chunk_from_row(row: FilingChunkModel) -> FilingChunk:
        return FilingChunk.model_validate(
            {
                **json.loads(row.chunk_json),
                "text": row.text,
                "token_count": row.token_count,
            }
        )

    @staticmethod
    async def _load_manifest(
        session: AsyncSession, corpus_id: str
    ) -> FilingCorpusManifest | None:
        stored = await session.get(FilingCorpusModel, corpus_id)
        if stored is None:
            return None
        members = (
            await session.scalars(
                select(FilingCorpusDocumentModel)
                .where(FilingCorpusDocumentModel.corpus_id == corpus_id)
                .order_by(FilingCorpusDocumentModel.position)
            )
        ).all()
        return FilingCorpusManifest.model_validate(
            {
                "corpus_id": stored.corpus_id,
                "asset": stored.asset,
                "issuer_cik": stored.issuer_cik,
                "as_of": stored.as_of_utc,
                "documents": [
                    FilingDocumentVersion(
                        document_id=member.document_id,
                        content_sha256=member.content_sha256,
                    )
                    for member in members
                ],
                "index_version": stored.index_version,
                "status": stored.status,
            }
        )
