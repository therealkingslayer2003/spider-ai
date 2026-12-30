"""Versioned SEC filing corpus and evidence contracts shared by every filing feature."""

from datetime import date
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    FiniteFloat,
    HttpUrl,
    StringConstraints,
    model_validator,
)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Cik = Annotated[str, StringConstraints(pattern=r"^\d{10}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
FilingForm = Literal["10-K", "10-Q", "8-K"]


class FilingDocument(BaseModel):
    """One SEC HTML file; an exhibit is a separate document in the same filing."""

    document_id: Text
    issuer_cik: Cik
    accession_number: Text
    filename: Text
    form: FilingForm
    exhibit_type: Text | None = None
    source_url: HttpUrl
    published_at: AwareDatetime
    report_period_end: date | None = None
    raw_file_ref: Text | None = None
    content_sha256: Sha256 | None = None


class FilingDocumentVersion(BaseModel):
    document_id: Text
    content_sha256: Sha256


class ParsedFilingTableCell(BaseModel):
    column: int = Field(ge=0)
    colspan: int = Field(ge=1)
    rowspan: int = Field(ge=1)
    text: str
    source_locator: Text


class ParsedFilingTableRow(BaseModel):
    source_locator: Text
    cells: list[ParsedFilingTableCell]


class ParsedFilingBlock(BaseModel):
    order: int = Field(ge=0)
    kind: Literal["heading", "paragraph", "table"] = "paragraph"
    text: Text
    section_path: list[Text] = Field(default_factory=list)
    source_locator: Text
    table_rows: list[ParsedFilingTableRow] = Field(default_factory=list)


class ParsedFilingDocument(BaseModel):
    document: FilingDocumentVersion
    parser_version: Text
    blocks: list[ParsedFilingBlock]


class FilingChunk(BaseModel):
    chunk_id: Text
    document: FilingDocumentVersion
    text: Text
    section_path: list[Text] = Field(default_factory=list)
    position: int = Field(ge=0)
    source_locator: Text
    token_count: int = Field(gt=0)
    parser_version: Text
    splitter_version: Text
    # Written for search, not filing text: never quote or cite it as evidence.
    context: str = Field(default="", exclude=True)


class FilingCorpusManifest(BaseModel):
    """Reusable corpus selection; research runs reference its ID and version.

    ``as_of`` is the corpus's own knowledge time: the latest publication time
    among its documents, not the research cutoff of the run that built it. Any
    run whose as_of is at or after it may use the corpus.
    """

    corpus_id: Text
    asset: Text
    issuer_cik: Cik
    as_of: AwareDatetime
    documents: list[FilingDocumentVersion]
    index_version: Text | None = None
    status: Literal["selected", "indexing", "ready", "failed"]

    @model_validator(mode="after")
    def ready_requires_index_version(self) -> "FilingCorpusManifest":
        if self.status == "ready" and self.index_version is None:
            raise ValueError("A ready filing corpus requires an index version")
        return self


class FilingCorpusVersion(BaseModel):
    corpus_id: Text
    index_version: Text


class FilingCorpusCleanup(BaseModel):
    """What one cleanup removed after a new corpus became ready."""

    removed_corpora: list[FilingCorpusVersion] = Field(default_factory=list)
    deleted_chunks: int = Field(default=0, ge=0)
    deleted_collections: int = Field(default=0, ge=0)


class FilingRetrievalRequest(BaseModel):
    """Internal research-run selection; never part of the public user request."""

    research_id: Text
    question: Text
    asset: Text
    issuer_cik: Cik
    as_of: AwareDatetime
    corpus: FilingCorpusVersion
    top_k: int = Field(gt=0)
    judgement: bool = Field(
        default=False, description="Only an opinion can settle the question"
    )
    share_price_forecast: bool = Field(
        default=False, description="It asks what the share price will do"
    )


class FilingEvidenceSource(BaseModel):
    document: FilingDocumentVersion
    accession_number: Text
    filename: Text
    form: FilingForm
    exhibit_type: Text | None = None
    source_url: HttpUrl
    published_at: AwareDatetime
    report_period_end: date | None = None
    section_path: list[Text] = Field(default_factory=list)
    source_locator: Text


class FilingEvidenceExcerpt(BaseModel):
    rank: int = Field(ge=1)
    chunk_id: Text
    text: Text
    # Written for search, not filing text: never quote or cite it as evidence.
    context: str = ""
    # The table's own title and unit, when splitting left them in another passage.
    table_title: str = ""
    table_unit: str = ""
    # The same passage with every table number beside its column heading, for the model
    # and the figure check. Quote ``text``: it is what the filing prints.
    labelled_text: str = ""
    source: FilingEvidenceSource
    retrieval_distance: FiniteFloat | None = None


class FilingVectorMatch(BaseModel):
    chunk_id: Text
    distance: FiniteFloat


class FilingEvidenceBundle(BaseModel):
    request: FilingRetrievalRequest
    parser_version: Text
    splitter_version: Text
    embedding_version: Text
    ranking_version: Text = "dense-v1"
    excerpts: list[FilingEvidenceExcerpt] = Field(min_length=1)


class FilingContextBudget(BaseModel):
    count_kind: Literal["local_tokenizer", "estimated"]
    counter_version: Text
    model_context_window_tokens: int = Field(gt=0)
    reserved_output_tokens: int = Field(gt=0)
    safety_margin_tokens: int = Field(ge=0)
    input_limit_tokens: int = Field(gt=0)
    prompt_tokens_estimated: int = Field(ge=0)
    context_tokens_estimated: int = Field(ge=0)
    remaining_input_tokens_estimated: int = Field(ge=0)
    deduplicated_chunks: int = Field(ge=0)
    budget_excluded_chunks: int = Field(ge=0)


class FilingPackedContext(BaseModel):
    request: FilingRetrievalRequest
    embedding_version: Text
    prompt_version: Text
    formatted_context: str
    citations: dict[str, FilingEvidenceExcerpt]
    included_chunk_ids: list[Text]
    excluded_chunk_ids: list[Text]
    budget: FilingContextBudget
