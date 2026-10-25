"""Validate versioned JSONL gold cases before any provider is constructed."""

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path

from pydantic import ValidationError

from evals.thesis_rag.models import (
    RagEvalCase,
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
        if manifest.dataset_version != f"MA-NVDA-AMZN-10-Q-{digest[:16]}":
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
