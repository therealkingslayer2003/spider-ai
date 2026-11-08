"""Data-driven gold curation and original-source verification."""

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.domain.schemas.thesis_rag import FilingChunk, FilingCorpusManifest
from evals.thesis_rag.build_gold_dataset import (
    OUTPUT,
    SOURCE_DIR,
    build,
    load_annotations,
)
from evals.thesis_rag.dataset import (
    DatasetLoader,
    EvalDatasetError,
    validate_chunk_mapping,
)
from evals.thesis_rag.models import RagEvalChunkMapping
from evals.thesis_rag.verify_gold_dataset import verify


def _dataset():
    return DatasetLoader().load(OUTPUT)


def _have_originals() -> bool:
    return all(
        (SOURCE_DIR / filing.local_filename).exists() for filing in load_annotations()
    )


def test_gold_manifest_balance_and_review_gate() -> None:
    dataset = _dataset()
    annotations = load_annotations()
    annotated_cases = [case for filing in annotations for case in filing.cases]
    assert dataset.manifest.case_count == len(annotated_cases)
    assert len(dataset.manifest.source_documents) == len(annotations)
    assert Counter(case.asset for case in dataset.cases) == {
        filing.asset: len(filing.cases) for filing in annotations
    }
    assert Counter(case.task for case in dataset.cases) == Counter(
        case.task for case in annotated_cases
    )
    assert Counter(case.expected_status for case in dataset.cases) == Counter(
        case.expected_status for case in annotated_cases
    )
    assert Counter(case.split for case in dataset.cases) == Counter(
        case.split for case in annotated_cases
    )
    assert len(DatasetLoader.select(dataset)) == sum(
        case.review_status == "approved" for case in dataset.cases
    )
    assert len(DatasetLoader.select(dataset, include_pending=True)) == len(
        [case for case in annotated_cases if case.review_status != "rejected"]
    )
    assert len({case.question.casefold() for case in dataset.cases}) == len(
        annotated_cases
    )
    assert all(case.gold_evidence for case in dataset.cases)
    assert all(
        case.required_facts and case.acceptable_interpretations
        for case in dataset.cases
        if case.task != "answer"
    )
    assert all(
        passage.source.published_at <= case.as_of
        for case in dataset.cases
        for passage in case.gold_evidence
    )
    assert all(
        case.evidence_limitation and case.metric_exclusions
        for case in dataset.cases
        if case.expected_status == "insufficient_evidence"
    )
    assert any(
        passage.unit_context for case in dataset.cases for passage in case.gold_evidence
    )
    assert any(
        passage.alternative_group
        for case in dataset.cases
        for passage in case.gold_evidence
    )


@pytest.mark.skipif(
    not _have_originals(), reason="Original SEC HTML files are not installed"
)
def test_gold_passages_and_metadata_match_original_sec_html() -> None:
    dataset = _dataset()
    assert verify(dataset, SOURCE_DIR) == {
        "cases": len(dataset.cases),
        "sources": len(dataset.manifest.source_documents),
        "passages": sum(len(case.gold_evidence) for case in dataset.cases),
    }
    rebuilt_manifest, rebuilt_cases = build()
    assert rebuilt_manifest == dataset.manifest
    assert rebuilt_cases == dataset.cases


@pytest.mark.skipif(
    not _have_originals(), reason="Original SEC HTML files are not installed"
)
def test_source_verifier_rejects_changed_gold_text() -> None:
    dataset = _dataset().model_copy(deep=True)
    dataset.cases[0].gold_evidence[0].text += " ungrounded"
    with pytest.raises(ValueError, match="differs from original HTML annotations"):
        verify(dataset, SOURCE_DIR)


def test_chunk_map_is_bound_to_dataset_and_ready_corpus() -> None:
    dataset = _dataset()
    selected = dataset.cases[0]
    source = selected.gold_evidence[0].source.document
    corpus = FilingCorpusManifest(
        corpus_id="isolated-eval-corpus",
        asset=selected.asset,
        issuer_cik=selected.issuer_cik,
        as_of=selected.as_of,
        documents=[source],
        index_version="index-v1",
        status="ready",
    )
    mapping = RagEvalChunkMapping(
        dataset_sha256=dataset.manifest.content_sha256,
        corpus={"corpus_id": corpus.corpus_id, "index_version": "stale-index"},
        parser_version="parser-v1",
        splitter_version="splitter-v1",
        anchor_chunk_ids={},
        case_relevant_chunk_ids={},
    )
    with pytest.raises(EvalDatasetError, match="another dataset or index"):
        validate_chunk_mapping(dataset, mapping, corpus, [])
    corpus.status = "selected"
    with pytest.raises(EvalDatasetError, match="ready corpus"):
        validate_chunk_mapping(dataset, mapping, corpus, [])
    corpus.status = "ready"
    mapping.corpus.index_version = corpus.index_version
    anchors = {
        passage.anchor_id: passage
        for case in dataset.cases
        if case.asset == selected.asset
        for passage in case.gold_evidence
    }
    chunks = [
        FilingChunk(
            chunk_id=f"eval-chunk-{index}",
            document=passage.source.document,
            text="source text",
            position=index,
            source_locator=passage.source.source_locator,
            token_count=2,
            parser_version=mapping.parser_version,
            splitter_version=mapping.splitter_version,
        )
        for index, passage in enumerate(anchors.values())
    ]
    mapping.anchor_chunk_ids = {
        anchor_id: [chunk.chunk_id]
        for anchor_id, chunk in zip(anchors, chunks, strict=True)
    }
    mapping.case_relevant_chunk_ids = {
        case.case_id: [mapping.anchor_chunk_ids[case.gold_evidence[0].anchor_id][0]]
        for case in dataset.cases
        if case.asset == selected.asset
        and case.expected_status != "insufficient_evidence"
    }
    validate_chunk_mapping(dataset, mapping, corpus, chunks)
    removed_anchor = next(iter(mapping.anchor_chunk_ids))
    removed_chunk_ids = mapping.anchor_chunk_ids.pop(removed_anchor)
    with pytest.raises(EvalDatasetError, match="cover selected"):
        validate_chunk_mapping(dataset, mapping, corpus, chunks)
    mapping.anchor_chunk_ids[removed_anchor] = removed_chunk_ids
    removed_case_ids = mapping.case_relevant_chunk_ids.pop(selected.case_id)
    with pytest.raises(EvalDatasetError, match="Case relevance mapping missing"):
        validate_chunk_mapping(dataset, mapping, corpus, chunks)
    mapping.case_relevant_chunk_ids[selected.case_id] = removed_case_ids
    mapping.case_relevant_chunk_ids[selected.case_id] = ["outside-corpus"]
    with pytest.raises(EvalDatasetError, match="leaves its corpus"):
        validate_chunk_mapping(dataset, mapping, corpus, chunks)


def test_manifest_has_portable_source_refs() -> None:
    dataset = _dataset()
    annotations = load_annotations()
    for source in dataset.manifest.source_documents:
        assert source.source_url.host == "www.sec.gov"
        assert source.filename in str(source.source_url)
        assert source.content_sha256 in {
            filing.source.content_sha256 for filing in annotations
        }
        assert not any(part in source.filename for part in ("/Users/", "data/"))
    assert Path(OUTPUT).name == "thesis_rag_gold.jsonl"


def test_new_filing_needs_only_an_annotation_file(tmp_path: Path) -> None:
    curation_dir = tmp_path / "annotations"
    source_dir = tmp_path / "html"
    curation_dir.mkdir()
    source_dir.mkdir()
    raw = (
        b'<html><body><ix:nonnumeric name="dei:EntityCentralIndexKey">'
        b'0000000001</ix:nonnumeric><ix:nonnumeric name="dei:DocumentType">'
        b'10-Q</ix:nonnumeric><ix:nonnumeric name="dei:DocumentPeriodEndDate">'
        b"June 30, 2026</ix:nonnumeric><div><table><tr><th>Three months ended "
        b"June 30, 2026</th></tr><tr><td>Revenue</td><td>$10 million</td>"
        b"</tr></table></div></body></html>"
    )
    (source_dir / "sample.html").write_bytes(raw)
    accession = "0000000001-26-000001"
    filename = "sample.htm"
    payload = {
        "asset": "SAMPLE",
        "local_filename": "sample.html",
        "source": {
            "accession_number": accession,
            "filename": filename,
            "published_at": "2026-07-31T12:00:00Z",
            "content_sha256": hashlib.sha256(raw).hexdigest(),
        },
        "default_as_of": datetime(2026, 8, 1, tzinfo=UTC).isoformat(),
        "anchors": {
            "revenue": {
                "source_locator": (
                    "body:nth-of-type(1) > div:nth-of-type(1) > table:nth-of-type(1)"
                ),
                "section_path": ["Operations"],
            }
        },
        "cases": [
            {
                "case_id": "sample_q2_revenue",
                "task": "answer",
                "question": "What was sample revenue for Q2 2026?",
                "split": "development",
                "review_status": "pending_manual_review",
                "expected_status": "answered",
                "reference_answer": "$10 million",
                "required_facts": ["Q2 revenue was $10 million."],
                "evidence": [{"anchor": "revenue"}],
            }
        ],
    }
    (curation_dir / "sample.json").write_text(json.dumps(payload), encoding="utf-8")
    (source_dir / "sample2.html").write_bytes(raw)
    second = json.loads(json.dumps(payload))
    second["local_filename"] = "sample2.html"
    second["source"]["accession_number"] = "0000000001-26-000002"
    second["source"]["filename"] = "sample2.htm"
    second["source"]["published_at"] = "2026-08-01T12:00:00Z"
    second["default_as_of"] = "2026-08-02T00:00:00Z"
    second["cases"][0]["case_id"] = "sample_later_q2_revenue"
    second["cases"][0]["question"] = (
        "What did the later sample filing report for Q2 revenue?"
    )
    (curation_dir / "sample2.json").write_text(json.dumps(second), encoding="utf-8")
    manifest, cases = build(curation_dir, source_dir)
    assert manifest.dataset_version.startswith("THESIS-RAG-GOLD-")
    assert len(cases) == 2
    assert all("Revenue | $10 million" in case.gold_evidence[0].text for case in cases)
    assert cases[0].gold_evidence[0].anchor_id != cases[1].gold_evidence[0].anchor_id
