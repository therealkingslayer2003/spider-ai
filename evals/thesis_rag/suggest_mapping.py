"""Suggest gold-anchor to indexed-chunk matches for manual review."""

import argparse
import asyncio
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from app.infrastructure.db.database import Database
from app.infrastructure.db.filing_metadata_repository import SqlFilingMetadataRepository
from evals.thesis_rag.dataset import DatasetLoader

_WORDS = re.compile(r"[\w$,.%-]+", re.UNICODE)


def _similarity(gold: str, candidate: str) -> float:
    gold_terms = Counter(_WORDS.findall(gold.casefold()))
    if not gold_terms:
        return 0.0
    candidate_terms = Counter(_WORDS.findall(candidate.casefold()))
    return sum((gold_terms & candidate_terms).values()) / sum(gold_terms.values())


async def suggest(dataset_path: Path, catalog_path: Path, output: Path) -> None:
    dataset = DatasetLoader().load(dataset_path)
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if catalog["dataset_sha256"] != dataset.manifest.content_sha256:
        raise ValueError("Catalog belongs to another gold dataset")
    database = Database(Path(catalog["db_path"]))
    result: dict[str, Any] = {
        "dataset_sha256": dataset.manifest.content_sha256,
        "corpora": [],
    }
    try:
        metadata = SqlFilingMetadataRepository(database)
        for entry in catalog["corpora"]:
            manifest = await metadata.get_ready_manifest(entry["corpus_id"])
            if manifest is None or manifest.index_version != entry["index_version"]:
                raise ValueError("Catalog points to a missing or stale index")
            ids = await metadata.get_indexed_chunk_ids(manifest.corpus_id)
            chunks = await metadata.get_chunks(ids)
            anchors = {
                passage.anchor_id: passage
                for case in dataset.cases
                if case.issuer_cik == manifest.issuer_cik
                and case.as_of == manifest.as_of
                for passage in case.gold_evidence
            }
            suggestions = {}
            for anchor_id, passage in anchors.items():
                ranked = sorted(
                    (
                        (_similarity(passage.text, chunk.text), chunk)
                        for chunk in chunks
                        if chunk.document == passage.source.document
                    ),
                    key=lambda pair: (-pair[0], pair[1].position),
                )[:5]
                suggestions[anchor_id] = [
                    {
                        "chunk_id": chunk.chunk_id,
                        "overlap": round(score, 4),
                        "source_locator": chunk.source_locator,
                        "preview": chunk.text[:200],
                    }
                    for score, chunk in ranked
                ]
            result["corpora"].append(
                {
                    "asset": entry["asset"],
                    "corpus_id": manifest.corpus_id,
                    "index_version": manifest.index_version,
                    "parser_version": chunks[0].parser_version,
                    "splitter_version": chunks[0].splitter_version,
                    "suggestions_for_manual_review": suggestions,
                }
            )
    finally:
        await database.close()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset", type=Path, default=Path("evals/datasets/thesis_rag_gold.jsonl")
    )
    parser.add_argument("--corpora-catalog", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(suggest(args.dataset, args.corpora_catalog, args.output))
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
