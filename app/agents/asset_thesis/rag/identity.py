import hashlib
import json
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

from app.domain.schemas.thesis_rag import FilingDocumentVersion


def _key(prefix: str, parts: object) -> str:
    encoded = json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode()
    return f"{prefix}-{hashlib.sha256(encoded).hexdigest()}"


def make_document_id(issuer_cik: str, accession: str, filename: str) -> str:
    """A filing's primary document and each exhibit have different identities."""
    return _key("sec-doc", [issuer_cik, accession, filename])


def make_chunk_id(
    document: FilingDocumentVersion,
    *,
    parser_version: str,
    splitter_version: str,
    position: int,
    source_locator: str,
    text: str,
) -> str:
    return _key(
        "sec-chunk",
        [
            document.document_id,
            document.content_sha256,
            parser_version,
            splitter_version,
            position,
            source_locator,
            text,
        ],
    )


def make_corpus_id(
    *,
    asset: str,
    issuer_cik: str,
    documents: Sequence[FilingDocumentVersion],
    index_version: str,
) -> str:
    """Identify indexed content, not the research run that first selected it.

    The research ``as_of`` is deliberately absent: runs with different cutoffs
    that select the same document versions share one corpus. Each run still
    checks that the corpus and every document were published by its own as_of.
    """
    if index_version is None or not index_version.strip():
        raise ValueError("Corpus identity requires an index version")
    refs = sorted((item.document_id, item.content_sha256) for item in documents)
    return _key(
        "sec-corpus",
        [asset.strip().upper(), issuer_cik, refs, index_version.strip()],
    )


def corpus_published_through(published: Iterable[datetime]) -> datetime:
    """A corpus's own as_of: the latest publication time among its documents."""
    moments = list(published)
    if not moments:
        raise ValueError("A filing corpus needs at least one document")
    if any(item.tzinfo is None or item.utcoffset() is None for item in moments):
        raise ValueError("Document publication times must be timezone-aware")
    return max(moments).astimezone(UTC)


def make_index_version(
    *,
    embedding_model_version: str,
    parser_version: str,
    splitter_version: str,
    context_version: str | None = None,
) -> str:
    parts = [embedding_model_version, parser_version, splitter_version]
    # Added only when used, so indexes without contexts keep their identity.
    return _key("sec-index", [*parts, context_version] if context_version else parts)
