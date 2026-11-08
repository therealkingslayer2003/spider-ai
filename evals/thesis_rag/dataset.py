"""Validate versioned JSONL gold cases before any provider is constructed."""

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path

from pydantic import ValidationError

from app.domain.schemas.thesis_rag import FilingChunk, FilingCorpusManifest
from evals.thesis_rag.models import (
    RagEvalCase,
    RagEvalChunkMapping,
    RagEvalDataset,
    RagEvalDatasetManifest,
    ReviewStatus,
    SourceDocument,
)


class EvalDatasetError(ValueError):
    """The dataset or its original-document references are not trustworthy."""


def dataset_digest(
    schema_version: str,
    source_documents: Iterable[SourceDocument],
    cases: Iterable[RagEvalCase],
) -> str:
    """Hash gold content without run IDs, paths, creation times or hash fields."""
    payload = {
        "schema_version": schema_version,
        "source_documents": [
            item.model_dump(mode="json")
            for item in sorted(
                source_documents,
                key=lambda item: (item.document_id, item.content_sha256),
            )
        ],
        "cases": [
            item.model_dump(mode="json")
            for item in sorted(cases, key=lambda item: item.case_id)
        ],
    }
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def dataset_version(digest: str) -> str:
    """Use content identity without encoding a fixed issuer roster in code."""
    return f"THESIS-RAG-GOLD-{digest[:16]}"


class DatasetLoader:
    def load(self, path: Path, *, manifest_path: Path | None = None) -> RagEvalDataset:
        manifest_path = manifest_path or path.with_suffix(".manifest.json")
        try:
            manifest = RagEvalDatasetManifest.model_validate_json(
                manifest_path.read_text(encoding="utf-8")
            )
            cases = [
                RagEvalCase.model_validate_json(line)
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        except (OSError, ValueError, ValidationError) as exc:
            raise EvalDatasetError(f"Invalid Thesis RAG dataset: {exc}") from exc
        if len(cases) != manifest.case_count:
            raise EvalDatasetError("Dataset case count differs from manifest")
        ids = [case.case_id for case in cases]
        if len(ids) != len(set(ids)):
            raise EvalDatasetError("Duplicate Thesis RAG case ID")
        digest = dataset_digest(
            manifest.schema_version, manifest.source_documents, cases
        )
        if manifest.content_sha256 != digest:
            raise EvalDatasetError("Dataset content checksum differs from manifest")
        if manifest.dataset_version != dataset_version(digest):
            raise EvalDatasetError("Dataset version does not match its content hash")

        documents = {
            (document.document_id, document.content_sha256): document
            for document in manifest.source_documents
        }
        if len(documents) != len(manifest.source_documents):
            raise EvalDatasetError("Duplicate source document in manifest")
        for case in cases:
            for passage in case.gold_evidence:
                key = (
                    passage.source.document.document_id,
                    passage.source.document.content_sha256,
                )
                source = documents.get(key)
                if source is None:
                    raise EvalDatasetError(
                        f"Unknown source document for {case.case_id}"
                    )
                if (
                    source.issuer_cik != case.issuer_cik
                    or source.accession_number != passage.source.accession_number
                    or source.filename != passage.source.filename
                    or source.form != passage.source.form
                    or source.source_url != passage.source.source_url
                    or source.published_at != passage.source.published_at
                    or source.report_period_end != passage.source.report_period_end
                ):
                    raise EvalDatasetError(
                        f"Source metadata differs for {case.case_id}"
                    )
        return RagEvalDataset(manifest=manifest, cases=cases)

    @staticmethod
    def select(
        dataset: RagEvalDataset,
        *,
        case_ids: list[str] | None = None,
        include_pending: bool = False,
    ) -> list[RagEvalCase]:
        allowed: set[ReviewStatus] = {"approved"}
        if include_pending:
            allowed.add("pending_manual_review")
        requested = set(case_ids or [])
        available = {case.case_id for case in dataset.cases}
        if requested - available:
            raise EvalDatasetError(
                f"Unknown case IDs: {', '.join(sorted(requested - available))}"
            )
        return [
            case
            for case in dataset.cases
            if case.review_status in allowed
            and (not requested or case.case_id in requested)
        ]


def validate_chunk_mapping(
    dataset: RagEvalDataset,
    mapping: RagEvalChunkMapping,
    corpus: FilingCorpusManifest,
    chunks: Iterable[FilingChunk],
    *,
    cases: Iterable[RagEvalCase] | None = None,
) -> None:
    """Accept a separately reviewed map only for its exact ready index."""
    if corpus.status != "ready" or corpus.index_version is None:
        raise EvalDatasetError("Chunk mapping requires a ready corpus")
    if (
        mapping.dataset_sha256 != dataset.manifest.content_sha256
        or mapping.corpus.corpus_id != corpus.corpus_id
        or mapping.corpus.index_version != corpus.index_version
    ):
        raise EvalDatasetError("Chunk mapping belongs to another dataset or index")
    scoped = [
        case
        for case in dataset.cases
        if case.asset == corpus.asset
        and case.issuer_cik == corpus.issuer_cik
        and case.as_of == corpus.as_of
    ]
    selected = list(cases) if cases is not None else scoped
    scoped_ids = {item.case_id for item in scoped}
    if any(case.case_id not in scoped_ids for case in selected):
        raise EvalDatasetError("Selected mapping cases differ from corpus scope")
    if not selected:
        raise EvalDatasetError("Chunk mapping corpus scope differs from cases")
    all_anchors = {
        passage.anchor_id: passage.source.document
        for case in scoped
        for passage in case.gold_evidence
    }
    anchors = {
        passage.anchor_id: passage.source.document
        for case in selected
        for passage in case.gold_evidence
    }
    if not set(mapping.anchor_chunk_ids).issubset(all_anchors):
        raise EvalDatasetError("Chunk mapping contains unknown corpus anchors")
    corpus_documents = {
        (item.document_id, item.content_sha256) for item in corpus.documents
    }
    gold_documents = {
        (item.document_id, item.content_sha256) for item in anchors.values()
    }
    if not gold_documents.issubset(corpus_documents):
        raise EvalDatasetError("Chunk mapping corpus documents differ from gold")
    if not set(anchors).issubset(mapping.anchor_chunk_ids):
        raise EvalDatasetError("Chunk mapping must cover selected corpus gold anchors")
    chunk_list = list(chunks)
    indexed_chunks = {chunk.chunk_id: chunk for chunk in chunk_list}
    if len(indexed_chunks) != len(chunk_list):
        raise EvalDatasetError("Indexed chunk IDs are duplicated")
    if not indexed_chunks:
        raise EvalDatasetError("Chunk mapping needs actual indexed chunks")
    if any(
        chunk.parser_version != mapping.parser_version
        or chunk.splitter_version != mapping.splitter_version
        or chunk.document not in corpus.documents
        for chunk in indexed_chunks.values()
    ):
        raise EvalDatasetError(
            "Chunk processing or document version differs from corpus"
        )
    for anchor_id, ids in mapping.anchor_chunk_ids.items():
        if not ids or len(ids) != len(set(ids)):
            raise EvalDatasetError(f"Invalid chunk IDs for {anchor_id}")
        if any(
            chunk_id not in indexed_chunks
            or indexed_chunks[chunk_id].document != all_anchors[anchor_id]
            for chunk_id in ids
        ):
            raise EvalDatasetError(f"Chunk map for {anchor_id} leaves its document")
    cases_by_id = {case.case_id: case for case in scoped}
    if not set(mapping.case_relevant_chunk_ids).issubset(cases_by_id):
        raise EvalDatasetError("Chunk map contains unknown corpus cases")
    for case in selected:
        if (
            case.expected_status != "insufficient_evidence"
            and case.case_id not in mapping.case_relevant_chunk_ids
        ):
            raise EvalDatasetError(f"Case relevance mapping missing for {case.case_id}")
    for case_id, ids in mapping.case_relevant_chunk_ids.items():
        case = cases_by_id[case_id]
        if (
            case.expected_status == "insufficient_evidence"
            or not ids
            or len(ids) != len(set(ids))
        ):
            raise EvalDatasetError(f"Invalid relevant chunk IDs for {case_id}")
        if any(chunk_id not in indexed_chunks for chunk_id in ids):
            raise EvalDatasetError(
                f"Case relevance map for {case_id} leaves its corpus"
            )
        source_ids = {
            chunk_id
            for passage in case.gold_evidence
            for chunk_id in mapping.anchor_chunk_ids.get(passage.anchor_id, [])
        }
        if not source_ids.intersection(ids):
            raise EvalDatasetError(
                f"Case relevance map for {case_id} needs a source-anchor chunk"
            )
