"""Versioned gold inputs and lossless per-case evaluation artifacts."""

from datetime import UTC, date, datetime
from typing import Final, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    FiniteFloat,
    HttpUrl,
    model_validator,
)

from app.filings.schemas import (
    Cik,
    FilingCorpusVersion,
    FilingEvidenceBundle,
    FilingEvidenceExcerpt,
    FilingEvidenceSource,
    FilingForm,
    FilingPackedContext,
    FilingRetrievalRequest,
    Sha256,
    Text,
)
from app.workflows.asset_thesis.prompts.filing import AnalysisTask
from app.workflows.asset_thesis.rag.schemas import FilingGenerationResult

SCHEMA_VERSION: Final[Literal["thesis-rag-eval-v1"]] = "thesis-rag-eval-v1"
JUDGE_RUBRIC_VERSION: Final = "thesis-rag-judges-v7-claim-only-citation-v1"
EvalMode = Literal["retrieval", "fixed_context", "end_to_end"]
ReviewStatus = Literal["pending_manual_review", "approved", "rejected"]
MetricStatus = Literal["scored", "not_applicable", "error", "unimplemented"]
CheckStatus = Literal["passed", "failed", "not_applicable"]


class SourceDocument(BaseModel):
    document_id: Text
    issuer_cik: Cik
    accession_number: Text
    filename: Text
    form: FilingForm
    source_url: HttpUrl
    published_at: AwareDatetime
    report_period_end: date | None = None
    content_sha256: Sha256


class GoldEvidencePassage(BaseModel):
    """Original-document anchor; current index chunk IDs are mapped separately."""

    anchor_id: Text
    source: FilingEvidenceSource
    text: Text
    alternative_group: Text | None = None
    unit_context: Text | None = None
    unit_locator: Text | None = None

    @model_validator(mode="after")
    def complete_unit_reference(self) -> "GoldEvidencePassage":
        if (self.unit_context is None) != (self.unit_locator is None):
            raise ValueError("Unit context needs both text and an original locator")
        return self


class RagEvalCase(BaseModel):
    case_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_]+$")
    asset: Text
    issuer_cik: Cik
    task: AnalysisTask
    question: Text
    as_of: AwareDatetime
    split: Literal["development", "holdout"]
    review_status: ReviewStatus = "pending_manual_review"
    tags: list[Text] = Field(default_factory=list)
    expected_status: Literal["answered", "partial_evidence", "insufficient_evidence"]
    reference_answer: Text | None = None
    required_facts: list[Text] = Field(default_factory=list)
    acceptable_interpretations: list[Text] = Field(default_factory=list)
    evidence_limitation: Text | None = None
    gold_evidence: list[GoldEvidencePassage] = Field(default_factory=list)
    metric_exclusions: dict[Text, Text] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_gold_scope(self) -> "RagEvalCase":
        if any(
            passage.source.published_at > self.as_of for passage in self.gold_evidence
        ):
            raise ValueError("Gold evidence must be published by the case as_of")
        anchors = [passage.anchor_id for passage in self.gold_evidence]
        if len(anchors) != len(set(anchors)):
            raise ValueError("Gold evidence anchor IDs must be unique per case")
        if (
            self.review_status == "approved"
            and self.expected_status != "insufficient_evidence"
            and not self.reference_answer
        ):
            raise ValueError("An approved answerable case needs a reference answer")
        return self


class RagEvalDatasetManifest(BaseModel):
    schema_version: Literal["thesis-rag-eval-v1"] = SCHEMA_VERSION
    dataset_version: Text
    content_sha256: Sha256
    hash_algorithm: Literal["sha256-canonical-json-v1"] = "sha256-canonical-json-v1"
    case_count: int = Field(gt=0)
    source_documents: list[SourceDocument] = Field(min_length=1)


class RagEvalDataset(BaseModel):
    manifest: RagEvalDatasetManifest
    cases: list[RagEvalCase]


class RagEvalChunkMapping(BaseModel):
    """Index-specific source locations and question relevance labels."""

    schema_version: Literal["thesis-rag-chunk-map-v2"] = "thesis-rag-chunk-map-v2"
    dataset_sha256: Sha256
    corpus: FilingCorpusVersion
    parser_version: Text
    splitter_version: Text
    anchor_chunk_ids: dict[str, list[Text]]
    case_relevant_chunk_ids: dict[str, list[Text]]


class MetricResult(BaseModel):
    metric: Text
    status: MetricStatus
    score: FiniteFloat | None = None
    reason: Text | None = None
    mode: Text | None = None
    duration_ms: FiniteFloat | None = None

    @model_validator(mode="after")
    def validate_score_state(self) -> "MetricResult":
        if (self.status == "scored") != (self.score is not None):
            raise ValueError("Only a scored metric may contain a score")
        if self.status != "scored" and self.reason is None:
            raise ValueError("An unscored metric needs a reason")
        return self


class CheckResult(BaseModel):
    check: Text
    status: CheckStatus
    reason: Text | None = None


class JudgeFinding(BaseModel):
    field_path: Text
    verdict: Literal["supported", "unsupported", "interpretation", "unclear"]
    reason: Text
    evidence_ids: list[Text] = Field(default_factory=list)


class SemanticJudgeResult(BaseModel):
    judge: Literal["citation_support", "facts_vs_interpretations"]
    status: MetricStatus
    findings: list[JudgeFinding] = Field(default_factory=list)
    reason: Text | None = None
    duration_ms: FiniteFloat | None = None

    @model_validator(mode="after")
    def validate_status(self) -> "SemanticJudgeResult":
        if self.status == "scored" and not self.findings:
            raise ValueError("A scored judge needs claim findings")
        if self.status != "scored" and not self.reason:
            raise ValueError("An unscored judge needs a reason")
        return self


class RagEvalRunConfig(BaseModel):
    dataset_version: Text
    dataset_sha256: Sha256
    corpus: FilingCorpusVersion
    top_k: int = Field(gt=0)
    generation_model: Text
    judge_model: Text | None = None
    judge_base_url: Text | None = None
    code_revision: Text | None = None
    ragas_version: Text
    settings: dict[str, str] = Field(default_factory=dict)
    rubric_version: Text = JUDGE_RUBRIC_VERSION
    factual_correctness_mode: Literal["precision", "recall", "f1"] = "f1"


class RagEvalRunArtifact(BaseModel):
    run_id: Text
    case_id: Text
    mode: EvalMode
    task: AnalysisTask
    request: FilingRetrievalRequest
    configuration: RagEvalRunConfig
    execution_error: Text | None = None
    variant: Literal["standard", "clean", "noisy"] = "standard"
    candidate_results: list[FilingEvidenceExcerpt] | None = None
    retrieval_result: FilingEvidenceBundle | None = None
    fixed_context_bundle: FilingEvidenceBundle | None = None
    packed_context: FilingPackedContext | None = None
    generation_result: FilingGenerationResult | None = None
    timings_ms: dict[str, FiniteFloat] = Field(default_factory=dict)
    checks: list[CheckResult] = Field(default_factory=list)
    metrics: list[MetricResult] = Field(default_factory=list)
    judges: list[SemanticJudgeResult] = Field(default_factory=list)


class RagEvalRunManifest(BaseModel):
    run_id: Text
    mode: EvalMode
    configuration: RagEvalRunConfig
    selected_case_ids: list[Text]
    baseline_run_id: Text | None = None
    created_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))


class RagEvalSummary(BaseModel):
    run_id: Text
    case_count: int = Field(ge=0)
    check_failures: int = Field(ge=0)
    execution_failures: int = Field(ge=0, default=0)
    metric_status_counts: dict[MetricStatus, int]
    mean_timings_ms: dict[str, FiniteFloat]
    baseline_run_id: Text | None = None
    metric_deltas: dict[str, FiniteFloat] = Field(default_factory=dict)
    regressions: dict[str, FiniteFloat] = Field(default_factory=dict)
    metric_means: dict[str, FiniteFloat] = Field(default_factory=dict)
    metric_counts: dict[str, int] = Field(default_factory=dict)
    breakdowns: dict[str, dict[str, FiniteFloat]] = Field(default_factory=dict)
    prompt_tokens_estimated: int = Field(ge=0, default=0)
    output_tokens_estimated: int = Field(ge=0, default=0)
    unreviewed_cases: int = Field(ge=0, default=0)
    clean_noisy_deltas: dict[str, FiniteFloat] = Field(default_factory=dict)
