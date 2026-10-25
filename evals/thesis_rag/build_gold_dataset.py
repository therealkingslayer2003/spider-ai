"""Build gold cases from per-filing annotations and original SEC HTML."""

import argparse
import gzip
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Literal, cast

from bs4 import BeautifulSoup, Tag
from pydantic import AwareDatetime, BaseModel, Field, HttpUrl

from app.agents.asset_thesis.rag.identity import make_document_id
from app.domain.schemas.thesis_rag import (
    FilingDocumentVersion,
    FilingEvidenceSource,
    FilingForm,
    Sha256,
    Text,
)
from app.llm.prompts.thesis_filing_prompt_builder import AnalysisTask
from evals.thesis_rag.dataset import DatasetLoader, dataset_digest, dataset_version
from evals.thesis_rag.models import (
    SCHEMA_VERSION,
    GoldEvidencePassage,
    RagEvalCase,
    RagEvalDatasetManifest,
    ReviewStatus,
    SourceDocument,
)

ROOT = Path(__file__).resolve().parents[2]
CURATION_DIR = ROOT / "evals/datasets/thesis_rag_sources"
SOURCE_DIR = ROOT / "data/sec-filings"
OUTPUT = ROOT / "evals/datasets/thesis_rag_gold.jsonl"
_LOCATOR_STEP = re.compile(r"([^:]+(?::[^:]+)?):nth-of-type\((\d+)\)")


class AnchorAnnotation(BaseModel):
    """A locator in the original, checksum-pinned HTML."""

    source_locator: str
    section_path: list[str] = Field(default_factory=list)
    unit_locator: str | None = None


class EvidenceAnnotation(BaseModel):
    anchor: str
    alternative_group: str | None = None


class CaseAnnotation(BaseModel):
    """Editorial labels; source identity and passage text are filled by the builder."""

    case_id: str
    task: AnalysisTask
    question: str
    as_of: AwareDatetime | None = None
    split: Literal["development", "holdout"]
    review_status: ReviewStatus
    tags: list[str] = Field(default_factory=list)
    expected_status: Literal["answered", "partial_evidence", "insufficient_evidence"]
    reference_answer: str | None = None
    required_facts: list[str] = Field(default_factory=list)
    acceptable_interpretations: list[str] = Field(default_factory=list)
    evidence_limitation: str | None = None
    evidence: list[EvidenceAnnotation] = Field(min_length=1)
    metric_exclusions: dict[str, str] = Field(default_factory=dict)


class SourceAnnotation(BaseModel):
    """Fields the original HTML cannot establish from its Inline XBRL tags."""

    accession_number: str = Field(pattern=r"^\d{10}-\d{2}-\d{6}$")
    filename: Text
    published_at: AwareDatetime
    content_sha256: Sha256


class FilingAnnotations(BaseModel):
    """One source file plus its anchors and curated questions."""

    asset: str
    local_filename: str
    source: SourceAnnotation
    default_as_of: AwareDatetime
    anchors: dict[str, AnchorAnnotation] = Field(min_length=1)
    cases: list[CaseAnnotation] = Field(min_length=1)


def load_annotations(curation_dir: Path = CURATION_DIR) -> list[FilingAnnotations]:
    paths = sorted(curation_dir.glob("*.json"))
    if not paths:
        raise ValueError(f"No filing annotations in {curation_dir}")
    return [
        FilingAnnotations.model_validate_json(path.read_text(encoding="utf-8"))
        for path in paths
    ]


def _normal(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _resolve(soup: BeautifulSoup, locator: str) -> Tag:
    current = soup.html
    if current is None:
        raise ValueError("Source HTML lacks an html element")
    for step in locator.split(" > "):
        match = _LOCATOR_STEP.fullmatch(step)
        if match is None:
            raise ValueError(f"Unsupported original DOM locator: {locator}")
        name, nth = match.group(1), int(match.group(2))
        children = [
            child
            for child in current.children
            if isinstance(child, Tag) and child.name == name
        ]
        if nth < 1 or nth > len(children):
            raise ValueError(f"Original DOM locator is stale: {locator}")
        current = children[nth - 1]
    return current


def _table_text(table: Tag) -> str:
    lines = []
    for row in table.find_all("tr"):
        cells = [
            _normal(cell.get_text(" ", strip=True))
            for cell in row.find_all(["td", "th"], recursive=False)
        ]
        if any(cells):
            lines.append(" | ".join(cell for cell in cells if cell))
    if not lines:
        raise ValueError("Gold table has no data rows")
    return "\n".join(lines)


def _ix_value(soup: BeautifulSoup, name: str) -> str:
    values = {
        _normal(tag.get_text(" ", strip=True))
        for tag in soup.find_all(attrs={"name": name})
    }
    if len(values) != 1:
        raise ValueError(f"Ambiguous original filing metadata: {name}")
    return values.pop()


def _read_original(
    filing: FilingAnnotations, source_dir: Path
) -> tuple[SourceDocument, BeautifulSoup]:
    local_name = filing.local_filename
    if Path(local_name).name != local_name:
        raise ValueError("Original filename must be a basename")
    raw = (source_dir / local_name).read_bytes()
    if local_name.endswith(".gz"):
        raw = gzip.decompress(raw)
    annotation = filing.source
    if Path(annotation.filename).name != annotation.filename:
        raise ValueError("SEC document filename must be a basename")
    if hashlib.sha256(raw).hexdigest() != annotation.content_sha256:
        raise ValueError(f"{filing.asset}: original HTML checksum changed")
    soup = BeautifulSoup(raw, "html.parser")
    cik = _ix_value(soup, "dei:EntityCentralIndexKey")
    form = _ix_value(soup, "dei:DocumentType")
    if form not in ("10-K", "10-Q", "8-K"):
        raise ValueError(f"{filing.asset}: unsupported SEC form {form}")
    period = datetime.strptime(
        _ix_value(soup, "dei:DocumentPeriodEndDate"), "%B %d, %Y"
    ).date()
    source = SourceDocument(
        document_id=make_document_id(
            cik, annotation.accession_number, annotation.filename
        ),
        issuer_cik=cik,
        accession_number=annotation.accession_number,
        filename=annotation.filename,
        form=cast(FilingForm, form),
        source_url=HttpUrl(
            f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
            f"{annotation.accession_number.replace('-', '')}/{annotation.filename}"
        ),
        published_at=annotation.published_at,
        report_period_end=period,
        content_sha256=annotation.content_sha256,
    )
    return source, soup


def _passage(
    filing: FilingAnnotations,
    source: SourceDocument,
    name: str,
    soup: BeautifulSoup,
    alternative_group: str | None,
) -> GoldEvidencePassage:
    try:
        annotation = filing.anchors[name]
    except KeyError as exc:
        raise ValueError(f"Unknown gold anchor {filing.asset}/{name}") from exc
    tag = _resolve(soup, annotation.source_locator)
    body_text = (
        _table_text(tag)
        if tag.name == "table"
        else _normal(tag.get_text(" ", strip=True))
    )
    if not body_text:
        raise ValueError(f"Empty gold anchor {filing.asset}/{name}")
    unit_text = None
    if annotation.unit_locator is not None:
        unit_tag = _resolve(soup, annotation.unit_locator)
        unit_text = _normal(unit_tag.get_text(" ", strip=True))
        if not unit_text:
            raise ValueError(f"Empty unit context {filing.asset}/{name}")
    return GoldEvidencePassage(
        anchor_id=f"{source.document_id}:{name}",
        source=FilingEvidenceSource(
            document=FilingDocumentVersion(
                document_id=source.document_id,
                content_sha256=source.content_sha256,
            ),
            accession_number=source.accession_number,
            filename=source.filename,
            form=source.form,
            source_url=source.source_url,
            published_at=source.published_at,
            report_period_end=source.report_period_end,
            section_path=annotation.section_path,
            source_locator=annotation.source_locator,
        ),
        text=f"{unit_text}\n{body_text}" if unit_text else body_text,
        alternative_group=alternative_group,
        unit_context=unit_text,
        unit_locator=annotation.unit_locator,
    )


def build(
    curation_dir: Path = CURATION_DIR,
    source_dir: Path = SOURCE_DIR,
) -> tuple[RagEvalDatasetManifest, list[RagEvalCase]]:
    filings = load_annotations(curation_dir)
    sources: list[SourceDocument] = []
    cases: list[RagEvalCase] = []
    for filing in filings:
        source, soup = _read_original(filing, source_dir)
        sources.append(source)
        for annotation in filing.cases:
            gold = [
                _passage(filing, source, item.anchor, soup, item.alternative_group)
                for item in annotation.evidence
            ]
            data = annotation.model_dump(exclude={"as_of", "evidence"})
            cases.append(
                RagEvalCase.model_validate(
                    {
                        **data,
                        "asset": filing.asset,
                        "issuer_cik": source.issuer_cik,
                        "as_of": annotation.as_of or filing.default_as_of,
                        "gold_evidence": gold,
                    }
                )
            )
    if len({source.document_id for source in sources}) != len(sources):
        raise ValueError("Curated source documents must be unique")
    if len({case.case_id for case in cases}) != len(cases):
        raise ValueError("Curated case IDs must be unique")
    if len({_normal(case.question).casefold() for case in cases}) != len(cases):
        raise ValueError("Curated questions must be distinct")
    digest = dataset_digest(SCHEMA_VERSION, sources, cases)
    manifest = RagEvalDatasetManifest(
        dataset_version=dataset_version(digest),
        content_sha256=digest,
        case_count=len(cases),
        source_documents=sources,
    )
    return manifest, cases


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--curation-dir", type=Path, default=CURATION_DIR)
    parser.add_argument("--source-dir", type=Path, default=SOURCE_DIR)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    manifest, cases = build(args.curation_dir, args.source_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(
            json.dumps(case.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)
            + "\n"
            for case in cases
        ),
        encoding="utf-8",
    )
    args.output.with_suffix(".manifest.json").write_text(
        json.dumps(
            manifest.model_dump(mode="json"),
            indent=2,
            ensure_ascii=False,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    DatasetLoader().load(args.output)
    print(f"{manifest.dataset_version}: {len(cases)} source-grounded cases")


if __name__ == "__main__":
    main()
