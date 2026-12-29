"""Validated defaults for prepared, corpus-scoped Thesis RAG evaluations."""

from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from app.domain.schemas.thesis_rag import Cik, Sha256, Text


class PreparedCorpusEntry(BaseModel):
    asset: Text
    issuer_cik: Cik
    as_of: AwareDatetime
    corpus_id: Text
    index_version: Text
    document_count: int = Field(ge=1)
    chunk_count: int = Field(ge=1)
    chunk_mapping: Path | None = None

    @property
    def scope(self) -> tuple[str, str, datetime]:
        return self.asset.upper(), self.issuer_cik, self.as_of


class PreparedCorpusCatalog(BaseModel):
    schema_version: Literal["thesis-rag-corpora-v1"] = "thesis-rag-corpora-v1"
    dataset_sha256: Sha256
    dataset_path: Path | None = None
    db_path: Path
    chroma_path: Path
    default_run_output: Path | None = None
    corpora: list[PreparedCorpusEntry] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_scopes(self) -> "PreparedCorpusCatalog":
        scopes = [entry.scope for entry in self.corpora]
        if len(scopes) != len(set(scopes)):
            raise ValueError("Prepared corpus catalog has duplicate asset scopes")
        return self


def load_catalog(path: Path) -> PreparedCorpusCatalog:
    return PreparedCorpusCatalog.model_validate_json(path.read_text(encoding="utf-8"))


def resolve_catalog_path(catalog_path: Path, value: Path) -> Path:
    expanded = value.expanduser()
    return (
        expanded if expanded.is_absolute() else catalog_path.parent / expanded
    ).resolve()
