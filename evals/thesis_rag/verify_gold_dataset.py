"""Verify checked-in gold cases against per-filing annotations and original HTML."""

import argparse
from pathlib import Path

from evals.thesis_rag.build_gold_dataset import CURATION_DIR, OUTPUT, SOURCE_DIR, build
from evals.thesis_rag.dataset import DatasetLoader
from evals.thesis_rag.models import RagEvalDataset


def verify(
    dataset: RagEvalDataset,
    source_dir: Path,
    curation_dir: Path = CURATION_DIR,
) -> dict[str, int]:
    """Rebuild from originals and require exact agreement with the published gold."""
    manifest, cases = build(curation_dir, source_dir)
    if dataset.manifest != manifest:
        raise ValueError("Gold manifest differs from the curated original sources")
    if dataset.cases != cases:
        raise ValueError("Gold passage or case differs from original HTML annotations")
    return {
        "cases": len(cases),
        "sources": len(manifest.source_documents),
        "passages": sum(len(case.gold_evidence) for case in cases),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=OUTPUT)
    parser.add_argument("--source-dir", type=Path, default=SOURCE_DIR)
    parser.add_argument("--curation-dir", type=Path, default=CURATION_DIR)
    args = parser.parse_args()
    result = verify(
        DatasetLoader().load(args.dataset), args.source_dir, args.curation_dir
    )
    print(
        f"Verified {result['cases']} cases, "
        f"{result['passages']} original passages, "
        f"{result['sources']} filings"
    )


if __name__ == "__main__":
    main()
