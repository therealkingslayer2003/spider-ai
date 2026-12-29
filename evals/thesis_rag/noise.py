"""Controlled clean/noisy variants using curated, same-corpus SEC passages."""

import hashlib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.schemas.thesis_rag import FilingEvidenceExcerpt, Sha256
from evals.thesis_rag.models import RagEvalCase, RagEvalDataset


class NoiseVariants(BaseModel):
    schema_version: Literal["thesis-rag-noise-v1"] = "thesis-rag-noise-v1"
    dataset_sha256: Sha256
    distractor_anchor_ids: dict[str, list[str]] = Field(default_factory=dict)


def load_noise_variants(
    path: Path, dataset: RagEvalDataset
) -> tuple[NoiseVariants, str]:
    raw = path.read_bytes()
    variants = NoiseVariants.model_validate_json(raw)
    if variants.dataset_sha256 != dataset.manifest.content_sha256:
        raise ValueError("Noise variants belong to another gold dataset")
    return variants, hashlib.sha256(raw).hexdigest()


def distractors_for(
    case: RagEvalCase, dataset: RagEvalDataset, variants: NoiseVariants
) -> list[FilingEvidenceExcerpt]:
    if case.expected_status == "insufficient_evidence":
        raise ValueError("Noise variants require answerable cases")
    requested = variants.distractor_anchor_ids.get(case.case_id)
    if not requested:
        raise ValueError(f"No curated distractors for {case.case_id}")
    own = {passage.anchor_id for passage in case.gold_evidence}
    own_documents = {
        (passage.source.document.document_id, passage.source.document.content_sha256)
        for passage in case.gold_evidence
    }
    if len(requested) != len(set(requested)) or own.intersection(requested):
        raise ValueError("Distractors must be unique and distinct from required gold")
    available = {
        passage.anchor_id: passage
        for other in dataset.cases
        if other.issuer_cik == case.issuer_cik and other.as_of == case.as_of
        for passage in other.gold_evidence
        if (
            passage.source.document.document_id,
            passage.source.document.content_sha256,
        )
        in own_documents
    }
    results = []
    for rank, anchor in enumerate(requested, 1):
        passage = available.get(anchor)
        if passage is None or passage.source.published_at > case.as_of:
            raise ValueError(f"Distractor {anchor} is not in the selected corpus")
        results.append(
            FilingEvidenceExcerpt(
                rank=rank,
                chunk_id=f"noise:{anchor}",
                text=passage.text,
                source=passage.source,
            )
        )
    return results
