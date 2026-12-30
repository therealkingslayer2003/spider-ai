"""Offline checks for the stage-one Thesis RAG evaluation boundary."""

from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.domain.schemas.asset_thesis import ThesisClaim
from app.filings.schemas import (
    FilingCorpusVersion,
    FilingDocumentVersion,
    FilingEvidenceBundle,
    FilingEvidenceExcerpt,
    FilingEvidenceSource,
)
from app.workflows.asset_thesis.prompts.filing import ThesisFilingPromptBuilder
from app.workflows.asset_thesis.rag.analysis import SecFilingAnalyticalGenerator
from app.workflows.asset_thesis.rag.answer_context import FilingAnswerContextBuilder
from app.workflows.asset_thesis.rag.schemas import FilingResearchAnswer
from evals.thesis_rag.dataset import (
    DatasetLoader,
    EvalDatasetError,
    dataset_digest,
    dataset_version,
)
from evals.thesis_rag.evaluation import (
    DeterministicChecks,
    RagasEvaluator,
    SemanticJudges,
)
from evals.thesis_rag.models import (
    GoldEvidencePassage,
    MetricResult,
    RagEvalCase,
    RagEvalDatasetManifest,
    RagEvalRunConfig,
    RagEvalRunManifest,
    SourceDocument,
)
from evals.thesis_rag.reporting import ReportWriter, RunRecorder
from evals.thesis_rag.runner import EvalRunner

PUBLISHED = datetime(2026, 7, 30, 14, 28, tzinfo=UTC)
AS_OF = datetime(2026, 7, 31, tzinfo=UTC)
HASH = "a" * 64
VERSION = FilingDocumentVersion(document_id="sec-doc-test", content_sha256=HASH)
CORPUS = FilingCorpusVersion(corpus_id="sec-corpus-test", index_version="index-v1")


def _source() -> FilingEvidenceSource:
    return FilingEvidenceSource(
        document=VERSION,
        accession_number="0001141391-26-000083",
        filename="ma-20260630.htm",
        form="10-Q",
        source_url="https://www.sec.gov/Archives/test/ma-20260630.htm",
        published_at=PUBLISHED,
        report_period_end=date(2026, 6, 30),
        section_path=["Note 3. Revenue"],
        source_locator="body > table:nth-of-type(1) > tr:nth-of-type(3)",
    )


def _case() -> RagEvalCase:
    return RagEvalCase(
        case_id="ma_revenue_001",
        asset="MA",
        issuer_cik="0001141391",
        task="answer",
        question="What was Net Revenue?",
        as_of=AS_OF,
        split="development",
        review_status="approved",
        expected_status="answered",
        reference_answer="$9,277 million",
        required_facts=["Net Revenue was $9,277 million"],
        gold_evidence=[
            GoldEvidencePassage(
                anchor_id="operations_table_revenue",
                source=_source(),
                text="(in millions)\nNet Revenue | $ | 9,277",
            )
        ],
    )


def _source_document() -> SourceDocument:
    return SourceDocument(
        document_id=VERSION.document_id,
        issuer_cik="0001141391",
        accession_number=_source().accession_number,
        filename=_source().filename,
        form="10-Q",
        source_url=_source().source_url,
        published_at=PUBLISHED,
        report_period_end=date(2026, 6, 30),
        content_sha256=HASH,
    )


def _config(dataset_hash: str) -> RagEvalRunConfig:
    return RagEvalRunConfig(
        dataset_version=dataset_version(dataset_hash),
        dataset_sha256=dataset_hash,
        corpus=CORPUS,
        top_k=1,
        generation_model="test-chat",
        ragas_version="0.4.3",
    )


class _Counter:
    version = "test-counter-v1"
    count_kind = "local_tokenizer"

    def count_prompt(self, prompt: str) -> int:
        return len(prompt.split())

    def count_text(self, text: str) -> int:
        return len(text.split())


class _Model:
    def __init__(self) -> None:
        self.calls = 0

    async def generate(
        self, prompt: str, *, response_schema: type
    ) -> FilingResearchAnswer:
        self.calls += 1
        return FilingResearchAnswer(
            status="answered",
            answer=ThesisClaim(text="$9,277 million", evidence_ids=["E1"]),
        )


class _Retrieval:
    def __init__(self) -> None:
        self.calls = 0

    async def retrieve(self, request) -> FilingEvidenceBundle:
        self.calls += 1
        return FilingEvidenceBundle(
            request=request,
            parser_version="parser-v1",
            splitter_version="splitter-v1",
            embedding_version="embedding-v1",
            excerpts=[
                FilingEvidenceExcerpt(
                    rank=1,
                    chunk_id="canonical-chunk-1",
                    text="(in millions)\nNet Revenue | $ | 9,277",
                    source=_source(),
                    retrieval_distance=0.2,
                )
            ],
        )

    async def retrieve_with_candidates(self, request):
        result = await self.retrieve(request)
        return result, result.excerpts


def _runner() -> tuple[EvalRunner, _Retrieval, _Model]:
    retriever = _Retrieval()
    model = _Model()
    prompts = ThesisFilingPromptBuilder()
    counter = _Counter()
    return (
        EvalRunner(
            retriever,
            FilingAnswerContextBuilder(
                counter,
                prompts,
                context_window_tokens=4000,
                reserved_output_tokens=500,
                safety_margin_tokens=100,
            ),
            SecFilingAnalyticalGenerator(
                model, prompts, counter, model_version="test-chat"
            ),
            DeterministicChecks(),
            RagasEvaluator(
                None,
                timeout_seconds=2,
                context_precision_per_chunk_timeout_seconds=1,
                factual_timeout_seconds=4,
                retries=0,
                concurrency=1,
            ),
            SemanticJudges(
                model="judge-test",
                base_url="http://localhost:11434",
                timeout_seconds=2,
                retries=0,
            ),
        ),
        retriever,
        model,
    )


def test_dataset_loader_verifies_manifest_hash_and_source_scope(tmp_path) -> None:
    case = _case()
    source = _source_document()
    digest = dataset_digest("thesis-rag-eval-v1", [source], [case])
    manifest = RagEvalDatasetManifest(
        dataset_version=dataset_version(digest),
        content_sha256=digest,
        case_count=1,
        source_documents=[source],
    )
    path = tmp_path / "gold.jsonl"
    path.write_text(case.model_dump_json() + "\n", encoding="utf-8")
    path.with_suffix(".manifest.json").write_text(
        manifest.model_dump_json(), encoding="utf-8"
    )
    dataset = DatasetLoader().load(path)
    assert [item.case_id for item in DatasetLoader.select(dataset)] == [case.case_id]
    assert dataset_digest("thesis-rag-eval-v1", [source], [case]) == digest
    path.write_text(
        case.model_dump_json() + "\n" + case.model_dump_json(), encoding="utf-8"
    )
    with pytest.raises(EvalDatasetError, match="case count"):
        DatasetLoader().load(path)


@pytest.mark.asyncio
async def test_runner_modes_reuse_real_context_and_generation_services() -> None:
    case = _case()
    config = _config("b" * 64)
    runner, retrieval, model = _runner()
    retrieved = await runner.run_case(
        case, run_id="run1", mode="retrieval", configuration=config
    )
    assert retrieval.calls == 1 and model.calls == 0
    assert retrieved.retrieval_result is not None
    assert retrieved.packed_context is None
    assert retrieved.candidate_results is not None
    assert all(metric.score is None for metric in retrieved.metrics)
    assert {result.status for result in retrieved.checks} <= {
        "passed",
        "not_applicable",
    }

    fixed = await runner.run_case(
        case, run_id="run1", mode="fixed_context", configuration=config
    )
    assert retrieval.calls == 1 and model.calls == 1
    assert fixed.retrieval_result is None
    assert fixed.fixed_context_bundle is not None
    assert fixed.fixed_context_bundle.excerpts[0].chunk_id.startswith("gold:")
    assert fixed.generation_result is not None
    assert fixed.generation_result.answer.answer.text == "$9,277 million"
    assert all(result.status == "passed" for result in fixed.checks)
    assert (
        next(
            metric
            for metric in fixed.metrics
            if metric.metric == "ragas_context_precision"
        ).status
        == "not_applicable"
    )
    assert RagasEvaluator.inputs(fixed, case).packed_contexts == [
        fixed.packed_context.formatted_context
    ]

    end_to_end = await runner.run_case(
        case, run_id="run1", mode="end_to_end", configuration=config
    )
    assert retrieval.calls == 2 and model.calls == 2
    assert end_to_end.retrieval_result is not None
    assert end_to_end.packed_context is not None
    assert end_to_end.generation_result is not None
    assert all(result.status == "passed" for result in end_to_end.checks)

    future_source = _source().model_copy(
        update={"published_at": AS_OF + timedelta(days=1)}
    )
    future_excerpt = end_to_end.retrieval_result.excerpts[0].model_copy(
        update={"source": future_source}
    )
    future_bundle = end_to_end.retrieval_result.model_copy(
        update={"excerpts": [future_excerpt]}
    )
    tampered = end_to_end.model_copy(update={"retrieval_result": future_bundle})
    assert (
        next(
            check
            for check in DeterministicChecks.run(tampered, case)
            if check.check == "publication_date"
        ).status
        == "failed"
    )

    future_case = case.model_copy(update={"expected_status": "insufficient_evidence"})
    status_check = next(
        check
        for check in DeterministicChecks.run(end_to_end, future_case)
        if check.check == "expected_status"
    )
    assert status_check.status == "failed"
    assert status_check.reason == "Expected insufficient_evidence, got answered"


@pytest.mark.asyncio
async def test_recorder_and_report_keep_unscored_metrics_distinct_from_zero(
    tmp_path,
) -> None:
    case = _case()
    config = _config("b" * 64)
    runner, _, _ = _runner()
    artifact = await runner.run_case(
        case, run_id="run1", mode="fixed_context", configuration=config
    )
    manifest = RagEvalRunManifest(
        run_id="run1",
        mode="fixed_context",
        configuration=config,
        selected_case_ids=[case.case_id],
    )
    run_dir = RunRecorder().write(tmp_path, manifest, [artifact])
    summary = ReportWriter().write(run_dir, manifest, [artifact])
    assert summary.metric_status_counts["scored"] == 0
    assert summary.metric_status_counts["error"] > 0
    assert summary.check_failures == 0
    assert (run_dir / "artifacts.jsonl").exists()
    assert (run_dir / "case_results.jsonl").exists()
    assert (run_dir / "summary.md").exists()
    next_manifest = manifest.model_copy(update={"run_id": "run2"})
    assert ReportWriter.baseline_id(next_manifest, run_dir) == "run1"
    incompatible = next_manifest.model_copy(
        update={"configuration": config.model_copy(update={"top_k": 2})}
    )
    with pytest.raises(ValueError, match="different dataset"):
        ReportWriter.baseline_id(incompatible, run_dir)
    with pytest.raises(ValidationError, match="Only a scored metric"):
        MetricResult(metric="faithfulness", status="scored")
    assert MetricResult(metric="mrr", status="scored", score=0.0).score == 0.0


def test_pinned_ragas_metric_api_is_available() -> None:
    assert set(RagasEvaluator.metric_types()) == {
        "ragas_context_precision",
        "ragas_context_recall",
        "ragas_faithfulness",
        "ragas_factual_correctness",
    }
