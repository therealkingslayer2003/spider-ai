"""Rebuild the test companies' indexes under the current ``.env`` search settings:
``python -m evals.sec_analyst.index --out corpora.json [--asset ETSY]``.

Uses the filings already stored for the pinned corpora, so nothing is downloaded.
Point ``SPIDER_AI_DB_PATH`` and ``SPIDER_AI_CHROMA_PATH`` at a copy to compare
setups: a new index replaces the old one of the same filings.
"""

import argparse
import asyncio
import json
import logging
import time
from pathlib import Path

from app.composition.filings import get_filing_ingestion_service
from app.composition.shared import get_database
from app.core.config import get_settings
from app.filings.raw_store import FileRawFilingStore
from app.infrastructure.db.filing_metadata_repository import (
    SqlFilingMetadataRepository,
)
from evals.sec_analyst.models import SETS, corpora_path, load_corpora


async def rebuild(source: Path, out: Path, assets: list[str] | None) -> None:
    metadata = SqlFilingMetadataRepository(get_database())
    raw = FileRawFilingStore(get_settings().spider_ai_sec_filings_path)
    built = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    selections = {}
    # Read every selection first: publishing removes the index it replaces.
    for asset, corpus in load_corpora(source).items():
        if assets and asset not in assets:
            continue
        manifest = await metadata.get_ready_manifest(corpus.corpus_id)
        if manifest is None:
            raise ValueError(f"The pinned {asset} corpus is not in this database")
        documents = []
        for version in manifest.documents:
            document = await metadata.get_document(version)
            if document is None:
                raise ValueError(f"{asset} has a filing without its record")
            documents.append((document, await raw.read(version)))
        selections[asset] = (manifest.as_of, documents)
    for asset, (as_of, documents) in selections.items():
        started = time.perf_counter()
        ready = await get_filing_ingestion_service().ingest_documents(
            asset=asset, as_of=as_of, documents=documents
        )
        built[asset] = {
            "corpus_id": ready.corpus_id,
            "index_version": ready.index_version,
        }
        out.write_text(json.dumps(built, indent=2) + "\n", encoding="utf-8")
        print(f"{asset}: {time.perf_counter() - started:.0f}s", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", choices=SETS, default="v1")
    parser.add_argument("--source", type=Path, help="default: the pinned corpora")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--asset", action="append")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("app.filings.contextualizer").setLevel("INFO")
    asyncio.run(rebuild(args.source or corpora_path(args.set), args.out, args.asset))


if __name__ == "__main__":
    main()
