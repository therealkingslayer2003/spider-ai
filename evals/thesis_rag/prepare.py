"""Prepare reusable, isolated SQL/Chroma corpora for the curated SEC eval filings."""

import argparse
import gzip
import hashlib
from datetime import datetime
from pathlib import Path

from app.agents.asset_thesis.rag.chroma_index import ChromaFilingVectorIndex
from app.agents.asset_thesis.rag.embeddings import OllamaFilingEmbeddingGenerator
from app.agents.asset_thesis.rag.html_parser import SecHtmlFilingParser
from app.agents.asset_thesis.rag.raw_store import FileRawFilingStore
from app.agents.asset_thesis.rag.services import SecFilingIngestionService
from app.agents.asset_thesis.rag.splitter import (
    SecFilingChunkSplitter,
    SplitterSettings,
)
from app.agents.asset_thesis.rag.storage import FilingCorpusStorageService
from app.core.config import get_settings
from app.domain.schemas.thesis_rag import FilingDocument
from app.infrastructure.db.database import Database
from app.infrastructure.db.filing_metadata_repository import SqlFilingMetadataRepository
from app.llm.tokenization import NomicTokenCounter
from evals.asset_snapshot.config import get_eval_settings
from evals.thesis_rag.build_gold_dataset import SOURCE_DIR, load_annotations
from evals.thesis_rag.catalog import PreparedCorpusCatalog, load_catalog
from evals.thesis_rag.dataset import DatasetLoader
from evals.thesis_rag.models import RagEvalCase


async def prepare(
    dataset_path: Path,
    output_root: Path,
    *,
    source_dir: Path = SOURCE_DIR,
    assets: set[str] | None = None,
) -> Path:
    dataset = DatasetLoader().load(dataset_path)
    settings = get_settings()
    root = output_root.expanduser().resolve()
    if (
        root == settings.spider_ai_db_path.resolve().parent
        or root == settings.spider_ai_chroma_path.resolve()
    ):
        raise ValueError("Eval root must be isolated from application stores")
    root.mkdir(parents=True, exist_ok=True)
    db_path, chroma_path, raw_path = root / "eval.sqlite", root / "chroma", root / "raw"
    catalog_path = root / "corpora.json"
    previous = load_catalog(catalog_path) if catalog_path.is_file() else None
    previous_mappings = (
        {
            (entry.scope, entry.corpus_id, entry.index_version): entry.chunk_mapping
            for entry in previous.corpora
        }
        if previous and previous.dataset_sha256 == dataset.manifest.content_sha256
        else {}
    )
    if (
        db_path.resolve() == settings.spider_ai_db_path.resolve()
        or chroma_path.resolve() == settings.spider_ai_chroma_path.resolve()
    ):
        raise ValueError("Eval stores must be separate from application stores")
    source_files = {
        (
            item.source.accession_number,
            item.source.filename,
            item.source.content_sha256,
        ): item.local_filename
        for item in load_annotations()
    }
    grouped: dict[tuple[str, str, datetime], list[RagEvalCase]] = {}
    for case in dataset.cases:
        if assets is not None and case.asset.upper() not in assets:
            continue
        key = (case.asset.upper(), case.issuer_cik, case.as_of)
        grouped.setdefault(key, []).append(case)
    if not grouped:
        raise ValueError("No cases matched the selected assets")
    counter = NomicTokenCounter(settings.thesis_rag_tokenizer_cache_path)
    embeddings = OllamaFilingEmbeddingGenerator(
        model=settings.ollama_embedding_model,
        base_url=settings.ollama_base_url,
        model_revision=settings.ollama_embedding_model_revision,
        batch_size=settings.ollama_embedding_batch_size,
        max_input_chars=settings.ollama_embedding_max_input_chars,
        max_input_tokens=settings.ollama_embedding_max_input_tokens,
        token_counter=counter,
    )
    database = Database(db_path)
    metadata = SqlFilingMetadataRepository(database)
    index = ChromaFilingVectorIndex(chroma_path)
    service = SecFilingIngestionService(
        FilingCorpusStorageService(FileRawFilingStore(raw_path), metadata, index),
        SecHtmlFilingParser(),
        SecFilingChunkSplitter(
            SplitterSettings(
                max_tokens=settings.thesis_rag_chunk_max_tokens,
                max_chars=settings.thesis_rag_chunk_max_chars,
                overlap_tokens=settings.thesis_rag_chunk_overlap_tokens,
                embedding_max_tokens=settings.ollama_embedding_max_input_tokens,
                embedding_max_chars=settings.ollama_embedding_max_input_chars,
            ),
            counter,
        ),
        embeddings,
    )
    entries = []
    try:
        for (asset, cik, as_of), _cases in sorted(grouped.items()):
            selected_documents = [
                source
                for source in dataset.manifest.source_documents
                if source.issuer_cik == cik and source.published_at <= as_of
            ]
            if not selected_documents:
                raise ValueError(f"No indexed source documents for {asset} at {as_of}")
            documents = []
            for source in selected_documents:
                source_key = (
                    source.accession_number,
                    source.filename,
                    source.content_sha256,
                )
                local_filename = source_files.get(source_key)
                if local_filename is None:
                    raise ValueError(f"Missing original HTML for {source.document_id}")
                raw = (source_dir / local_filename).read_bytes()
                if local_filename.endswith(".gz"):
                    raw = gzip.decompress(raw)
                if hashlib.sha256(raw).hexdigest() != source.content_sha256:
                    raise ValueError(
                        f"Original HTML checksum changed for {source.document_id}"
                    )
                documents.append(
                    (FilingDocument(**source.model_dump(), raw_file_ref=None), raw)
                )
            ready = await service.ingest_documents(
                asset=asset, as_of=as_of, documents=documents
            )
            assert ready.index_version is not None
            entries.append(
                {
                    "asset": asset,
                    "issuer_cik": cik,
                    "as_of": as_of.isoformat(),
                    "corpus_id": ready.corpus_id,
                    "index_version": ready.index_version,
                    "document_count": len(ready.documents),
                    "chunk_count": len(
                        await metadata.get_indexed_chunk_ids(ready.corpus_id)
                    ),
                    "chunk_mapping": previous_mappings.get(
                        ((asset, cik, as_of), ready.corpus_id, ready.index_version)
                    ),
                }
            )
    finally:
        await database.close()
    prepared = PreparedCorpusCatalog.model_validate(
        {
            "dataset_sha256": dataset.manifest.content_sha256,
            "dataset_path": dataset_path.expanduser().resolve(),
            "db_path": db_path,
            "chroma_path": chroma_path,
            "default_run_output": (
                previous.default_run_output
                if previous
                and previous.dataset_sha256 == dataset.manifest.content_sha256
                else root / "runs"
            ),
            "corpora": entries,
        }
    )
    catalog_path.write_text(prepared.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return catalog_path


def main() -> int:
    import asyncio

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset", type=Path, default=Path("evals/datasets/thesis_rag_gold.jsonl")
    )
    parser.add_argument(
        "--output-root", type=Path, default=get_eval_settings().eval_rag_corpora_root
    )
    parser.add_argument(
        "--asset", action="append", help="prepare only this asset; repeatable"
    )
    args = parser.parse_args()
    print(
        asyncio.run(
            prepare(
                args.dataset,
                args.output_root,
                assets={asset.upper() for asset in args.asset} if args.asset else None,
            )
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
