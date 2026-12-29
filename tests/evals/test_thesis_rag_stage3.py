"""Offline checks for stage-three scoring boundaries and controlled variants."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from ragas.metrics.collections.factual_correctness.util import ClaimDecompositionInput
from ragas.metrics.collections.faithfulness.util import StatementFaithfulnessAnswer

import evals.thesis_rag.evaluation as evaluation_module
from app.domain.schemas.thesis_rag import FilingEvidenceBundle, FilingEvidenceExcerpt
from evals.asset_snapshot.config import EvalSettings
from evals.thesis_rag.calibrate import CalibrationExample
from evals.thesis_rag.dataset import DatasetLoader, dataset_digest, dataset_version
from evals.thesis_rag.evaluation import DeterministicRetrievalMetrics, RagasEvaluator
from evals.thesis_rag.judges import SemanticJudges, _claims
from evals.thesis_rag.models import (
    JudgeFinding,
    MetricResult,
    RagEvalChunkMapping,
    RagEvalDatasetManifest,
    RagEvalRunManifest,
    SemanticJudgeResult,
)
from evals.thesis_rag.noise import distractors_for, load_noise_variants
from evals.thesis_rag.ragas_metrics import align_statement_verdicts
from evals.thesis_rag.ragas_prompts import (
    ThesisClaimDecompositionPrompt,
    ThesisContextPrecisionPrompt,
    ThesisContextRecallPrompt,
    ThesisStatementGeneratorPrompt,
)
from evals.thesis_rag.reporting import ReportWriter, RunRecorder
from evals.thesis_rag.rescore import rescore
from evals.thesis_rag.run import _failed_artifact
from tests.evals.test_thesis_rag_eval_skeleton import (
    CORPUS,
    _case,
    _config,
    _runner,
    _source,
    _source_document,
)


def _ragas(llm: object) -> RagasEvaluator:
    return RagasEvaluator(
        llm,
        timeout_seconds=2,
        context_precision_per_chunk_timeout_seconds=1,
        factual_timeout_seconds=4,
        retries=0,
        concurrency=1,
    )


def test_ragas_statement_verdicts_align_to_requested_order() -> None:
    first = StatementFaithfulnessAnswer(
        statement="First claim.", reason="supported", verdict=1
    )
    second = StatementFaithfulnessAnswer(
        statement="Second claim.", reason="unsupported", verdict=0
    )
    extra = StatementFaithfulnessAnswer(
        statement="Unrequested claim.", reason="irrelevant", verdict=1
    )
    assert align_statement_verdicts(
        ["First claim.", "Second claim."], [second, extra, first]
    ) == [first, second]
    with pytest.raises(ValueError, match="omitted or rewrote"):
        align_statement_verdicts(["First claim.", "Missing claim."], [first, second])
    with pytest.raises(ValueError, match="non-binary"):
        align_statement_verdicts(
            ["First claim."],
            [first.model_copy(update={"verdict": 2})],
        )


@pytest.mark.asyncio
async def test_hit_mrr_separate_dense_candidates_and_final_ranking() -> None:
    case = _case()
    runner, _, _ = _runner()
    artifact = await runner.run_case(
        case, run_id="run", mode="end_to_end", configuration=_config("b" * 64)
    )
    assert artifact.retrieval_result is not None
    relevant = artifact.retrieval_result.excerpts[0]
    distractor = relevant.model_copy(update={"chunk_id": "unrelated", "rank": 1})
    artifact.candidate_results = [distractor, relevant.model_copy(update={"rank": 2})]
    mapping = RagEvalChunkMapping(
        dataset_sha256="b" * 64,
        corpus=CORPUS,
        parser_version="parser-v1",
        splitter_version="splitter-v1",
        anchor_chunk_ids={
            case.gold_evidence[0].anchor_id: ["alternative-valid", relevant.chunk_id]
        },
        case_relevant_chunk_ids={case.case_id: [relevant.chunk_id]},
    )
    scores = {
        result.metric: result
        for result in DeterministicRetrievalMetrics.evaluate(artifact, case, mapping)
    }
    assert scores["candidate_hit_at_k"].score == 1
    assert scores["candidate_mrr"].score == 0.5
    assert scores["final_hit_at_k"].score == 1
    assert scores["final_mrr"].score == 1
    assert scores["candidate_mrr"].mode == "k=2"
    wrong = mapping.model_copy(update={"dataset_sha256": "c" * 64})
    assert all(
        item.status == "error"
        for item in DeterministicRetrievalMetrics.evaluate(artifact, case, wrong)
    )
    missing = mapping.model_copy(
        update={"case_relevant_chunk_ids": {case.case_id: ["absent"]}}
    )
    missed = {
        result.metric: result
        for result in DeterministicRetrievalMetrics.evaluate(artifact, case, missing)
    }
    assert missed["candidate_hit_at_k"].score == 0.0
    assert missed["final_mrr"].score == 0.0


@pytest.mark.asyncio
async def test_shared_anchor_uses_question_specific_relevance() -> None:
    case = _case()
    other_case = case.model_copy(update={"case_id": "same_anchor_other_question"})
    runner, _, _ = _runner()
    artifact = await runner.run_case(
        case, run_id="run", mode="end_to_end", configuration=_config("b" * 64)
    )
    assert artifact.retrieval_result is not None
    source = artifact.retrieval_result.excerpts[0]
    alternative = source.model_copy(update={"chunk_id": "other-fact", "rank": 1})
    artifact.candidate_results = [alternative, source.model_copy(update={"rank": 2})]
    mapping = RagEvalChunkMapping(
        dataset_sha256="b" * 64,
        corpus=CORPUS,
        parser_version="parser-v1",
        splitter_version="splitter-v1",
        anchor_chunk_ids={case.gold_evidence[0].anchor_id: [source.chunk_id]},
        case_relevant_chunk_ids={
            case.case_id: [source.chunk_id],
            other_case.case_id: ["other-fact"],
        },
    )
    first = {
        m.metric: m
        for m in DeterministicRetrievalMetrics.evaluate(artifact, case, mapping)
    }
    second = {
        m.metric: m
        for m in DeterministicRetrievalMetrics.evaluate(artifact, other_case, mapping)
    }
    assert first["candidate_mrr"].score == 0.5
    assert second["candidate_mrr"].score == 1.0


def test_baseline_rejects_different_relevance_mapping() -> None:
    current = RagEvalRunManifest(
        run_id="current",
        mode="retrieval",
        configuration=_config("b" * 64),
        selected_case_ids=[_case().case_id],
    )
    baseline = current.model_copy(deep=True)
    current.configuration.settings["chunk_mapping_sha256"] = "a" * 64
    baseline.configuration.settings["chunk_mapping_sha256"] = "c" * 64
    with pytest.raises(ValueError, match="Baseline uses a different"):
        ReportWriter._require_compatible(current, baseline)


@pytest.mark.parametrize(
    "key",
    [
        "ragas_metric_set",
        "judge_num_predict",
        "judge_reasoning",
        "factual_decomposition_prompt_version",
        "statement_generator_prompt_version",
        "nli_alignment_version",
        "context_precision_prompt_version",
        "context_precision_reference_version",
        "context_recall_prompt_version",
    ],
)
def test_baseline_rejects_different_judge_processing(key: str) -> None:
    current = RagEvalRunManifest(
        run_id="current",
        mode="end_to_end",
        configuration=_config("b" * 64),
        selected_case_ids=[_case().case_id],
    )
    baseline = current.model_copy(deep=True)
    current.configuration.settings[key] = "current"
    baseline.configuration.settings[key] = "baseline"
    with pytest.raises(ValueError, match="Baseline uses a different"):
        ReportWriter._require_compatible(current, baseline)


@pytest.mark.asyncio
async def test_ragas_uses_retrieved_for_context_metrics_and_packed_for_generation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = _case()
    runner, _, _ = _runner()
    artifact = await runner.run_case(
        case, run_id="run", mode="end_to_end", configuration=_config("b" * 64)
    )
    assert artifact.packed_context is not None
    assert artifact.retrieval_result is not None
    extra = artifact.retrieval_result.excerpts[0].model_copy(
        update={"chunk_id": "not-packed", "text": "unpacked extra", "rank": 2}
    )
    artifact.retrieval_result.excerpts.append(extra)
    observed: dict[str, tuple[dict, dict]] = {}
    prompts: dict[str, type] = {}

    def metric_type(name: str):
        class FakeMetric:
            def __init__(self, _llm, **kwargs):
                self.options = kwargs

            async def ascore(self, **kwargs):
                observed[name] = (self.options, kwargs)
                if hasattr(self, "prompt"):
                    prompts[name] = type(self.prompt)
                if hasattr(self, "statement_generator_prompt"):
                    prompts[name] = type(self.statement_generator_prompt)
                return SimpleNamespace(value=0.75)

        return FakeMetric

    monkeypatch.setattr(
        RagasEvaluator,
        "metric_types",
        staticmethod(
            lambda: {
                name: metric_type(name)
                for name in (
                    "ragas_context_precision",
                    "ragas_context_recall",
                    "ragas_faithfulness",
                    "ragas_factual_correctness",
                )
            }
        ),
    )
    results = await _ragas(object()).evaluate(artifact, case)
    assert all(result.status == "scored" and result.score == 0.75 for result in results)
    assert (
        "unpacked extra" in observed["ragas_context_precision"][1]["retrieved_contexts"]
    )
    assert (
        "unpacked extra" not in observed["ragas_faithfulness"][1]["retrieved_contexts"]
    )
    assert observed["ragas_factual_correctness"][0]["mode"] == "f1"
    assert prompts["ragas_context_precision"] is ThesisContextPrecisionPrompt
    assert prompts["ragas_context_recall"] is ThesisContextRecallPrompt
    assert prompts["ragas_factual_correctness"] is ThesisClaimDecompositionPrompt
    assert prompts["ragas_faithfulness"] is ThesisStatementGeneratorPrompt
    assert observed["ragas_context_recall"][1]["reference"].startswith("- ")
    assert (
        observed["ragas_context_recall"][1]["user_input"]
        == observed["ragas_context_recall"][1]["reference"]
    )
    assert observed["ragas_context_precision"][1]["reference"].startswith("- ")
    factual_inputs = observed["ragas_factual_correctness"][1]
    assert factual_inputs["response"].startswith(f"Question: {case.question}\nAnswer:")
    assert factual_inputs["reference"].startswith(f"Question: {case.question}\nAnswer:")
    artifact.generation_result = None
    statuses = {
        result.metric: result.status
        for result in await _ragas(object()).evaluate(artifact, case)
    }
    assert statuses["ragas_faithfulness"] == "not_applicable"


def test_factual_decomposition_prompt_preserves_metric_period_and_amount() -> None:
    prompt = ThesisClaimDecompositionPrompt().to_string(
        ClaimDecompositionInput(
            response=(
                "Question: What were AWS net sales in Q2 2026?\n"
                "Answer: AWS net sales were $42,232 million in Q2 2026."
            ),
            atomicity="low",
            coverage="low",
        )
    )
    assert "AWS net sales" in prompt
    assert "$42,232 million" in prompt
    assert "Q2 2026" in prompt
    assert "Preserve exact metric names, amounts, units, and periods" in prompt
    assert "Albert Einstein" not in prompt


@pytest.mark.asyncio
async def test_context_precision_timeout_scales_with_chunk_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = _case()
    runner, _, _ = _runner()
    artifact = await runner.run_case(
        case, run_id="run", mode="retrieval", configuration=_config("b" * 64)
    )
    assert artifact.retrieval_result is not None
    artifact.retrieval_result.excerpts.append(
        artifact.retrieval_result.excerpts[0].model_copy(
            update={"chunk_id": "second", "rank": 2}
        )
    )
    waits: list[float] = []
    metrics: list[object] = []

    async def record_wait(awaitable, *, timeout):
        waits.append(timeout)
        return await awaitable

    class FakeMetric:
        def __init__(self, _llm, **kwargs):
            metrics.append(self)

        async def ascore(self, **kwargs):
            return SimpleNamespace(value=1.0)

    monkeypatch.setattr(evaluation_module.asyncio, "wait_for", record_wait)
    monkeypatch.setattr(
        RagasEvaluator,
        "metric_types",
        staticmethod(
            lambda: {name: FakeMetric for name in evaluation_module.RAGAS_METRICS}
        ),
    )
    await RagasEvaluator(
        object(),
        timeout_seconds=2,
        context_precision_per_chunk_timeout_seconds=3,
        factual_timeout_seconds=4,
        retries=0,
        concurrency=1,
    ).evaluate(artifact, case)
    assert waits == [6, 2]
    assert isinstance(metrics[0].prompt, ThesisContextPrecisionPrompt)


@pytest.mark.asyncio
async def test_insufficient_evidence_is_inapplicable_not_zero() -> None:
    case = _case().model_copy(
        update={"expected_status": "insufficient_evidence", "reference_answer": None}
    )
    runner, _, _ = _runner()
    artifact = await runner.run_case(
        case, run_id="run", mode="retrieval", configuration=_config("b" * 64)
    )
    assert all(
        metric.status == "not_applicable" and metric.score is None
        for metric in artifact.metrics
    )


class _JudgeClient:
    def __init__(self, *, invalid_citation: bool = False) -> None:
        self.invalid_citation = invalid_citation
        self.prompts: list[dict] = []

    async def generate(self, prompt: str, *, response_schema: type):
        payload = json.loads(prompt.splitlines()[-1])
        self.prompts.append(payload)
        findings = []
        for path, claim in payload["claims"].items():
            evidence_ids = ["E999"] if self.invalid_citation else claim["evidence_ids"]
            findings.append(
                {
                    "field_path": path,
                    "verdict": "unsupported"
                    if "incorrect" in claim["text"]
                    else "supported",
                    "reason": "Compared claim with supplied evidence",
                    "evidence_ids": evidence_ids,
                }
            )
        return response_schema.model_validate({"findings": findings})


@pytest.mark.asyncio
async def test_judges_cover_all_narrative_fields_and_reject_wrong_citations() -> None:
    case = _case()
    runner, _, _ = _runner()
    artifact = await runner.run_case(
        case, run_id="run", mode="fixed_context", configuration=_config("b" * 64)
    )
    assert artifact.generation_result is not None
    from app.domain.schemas.asset_thesis import ThesisClaim

    artifact.generation_result.answer.uncertainties.append(
        ThesisClaim(text="incorrect uncertainty", evidence_ids=["E1"])
    )
    client = _JudgeClient()
    result = await SemanticJudges(
        model="test",
        base_url="http://localhost",
        client=client,
        timeout_seconds=2,
        retries=0,
    ).evaluate(artifact)
    assert len(result) == 2
    assert all(item.status == "scored" for item in result)
    assert {finding.field_path for finding in result[0].findings} == {
        "answer.text",
        "uncertainties[0].text",
    }
    assert any(finding.verdict == "unsupported" for finding in result[0].findings)
    assert "full_packed_context" not in client.prompts[0]
    assert "full_packed_context" not in client.prompts[1]
    assert "question" not in client.prompts[0]
    assert "question" not in client.prompts[1]
    assert "full_packed_context" in client.prompts[2]
    assert "question" in client.prompts[2]
    bad = await SemanticJudges(
        model="test",
        base_url="http://localhost",
        client=_JudgeClient(invalid_citation=True),
        timeout_seconds=2,
        retries=0,
    ).evaluate(artifact)
    assert all(item.status == "error" for item in bad)


def test_real_source_noise_variants_are_same_scope_and_distinct() -> None:
    root = Path(__file__).resolve().parents[2]
    dataset = DatasetLoader().load(root / "evals/datasets/thesis_rag_gold.jsonl")
    variants, digest = load_noise_variants(
        root / "evals/datasets/thesis_rag_noise_variants.json", dataset
    )
    assert len(digest) == 64
    for case_id in variants.distractor_anchor_ids:
        case = next(case for case in dataset.cases if case.case_id == case_id)
        distractors = distractors_for(case, dataset, variants)
        assert distractors
        assert all(item.source.published_at <= case.as_of for item in distractors)
        assert all(
            item.source.document == case.gold_evidence[0].source.document
            for item in distractors
        )


def test_labelled_calibration_paths_cover_claim_fields() -> None:
    root = Path(__file__).resolve().parents[2]
    examples = [
        CalibrationExample.model_validate_json(line)
        for line in (root / "evals/datasets/thesis_rag_judge_calibration.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert len(examples) == 12
    assert len({item.example_id for item in examples}) == len(examples)
    for example in examples:
        paths = set(_claims(example.answer))
        assert all(set(labels) == paths for labels in example.expected.values())


@pytest.mark.asyncio
async def test_noisy_context_keeps_gold_and_distractor_within_budget() -> None:
    from app.domain.schemas.thesis_rag import FilingEvidenceExcerpt

    case = _case()
    runner, _, _ = _runner()
    distractor = FilingEvidenceExcerpt(
        rank=1,
        chunk_id="noise:settlement",
        text="Settlement exposure was $42 million.",
        source=_source(),
    )
    artifact = await runner.run_case(
        case,
        run_id="run",
        mode="fixed_context",
        configuration=_config("b" * 64),
        variant="noisy",
        distractors=[distractor],
    )
    assert artifact.packed_context is not None
    assert artifact.packed_context.included_chunk_ids == [
        f"gold:{case.case_id}:{case.gold_evidence[0].anchor_id}",
        distractor.chunk_id,
    ]
    assert artifact.packed_context.budget.prompt_tokens_estimated <= (
        artifact.packed_context.budget.input_limit_tokens
    )


@pytest.mark.asyncio
async def test_rescore_saved_artifact_without_retrieval_or_generation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EVAL_THESIS_RAG_MODEL", "")
    monkeypatch.setattr(
        "evals.thesis_rag.rescore.get_eval_settings",
        lambda: EvalSettings(_env_file=None),
    )
    case = _case()
    source = _source_document()
    digest = dataset_digest("thesis-rag-eval-v1", [source], [case])
    config = _config(digest).model_copy(
        update={"dataset_version": dataset_version(digest)}
    )
    dataset_path = tmp_path / "gold.jsonl"
    dataset_path.write_text(case.model_dump_json() + "\n", encoding="utf-8")
    dataset_path.with_suffix(".manifest.json").write_text(
        RagEvalDatasetManifest(
            dataset_version=dataset_version(digest),
            content_sha256=digest,
            case_count=1,
            source_documents=[source],
        ).model_dump_json(),
        encoding="utf-8",
    )
    runner, retriever, model = _runner()
    artifact = await runner.run_case(
        case, run_id="original", mode="fixed_context", configuration=config
    )
    assert retriever.calls == 0 and model.calls == 1
    source_dir = RunRecorder().write(
        tmp_path,
        RagEvalRunManifest(
            run_id="original",
            mode="fixed_context",
            configuration=config,
            selected_case_ids=[case.case_id],
        ),
        [artifact],
    )
    output = await rescore(
        source_run=source_dir,
        dataset_path=dataset_path,
        output=tmp_path / "rescored",
    )
    assert retriever.calls == 0 and model.calls == 1
    assert (output / "summary.json").is_file()
    case_results = (output / "case_results.jsonl").read_text()
    assert "Judge model not configured" in case_results
    assert "ragas_noise_sensitivity" not in case_results
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["configuration"]["settings"]["ragas_metric_set"] == ",".join(
        evaluation_module.RAGAS_METRICS
    )


def test_execution_failure_is_recorded_as_error_without_fabricated_stage_data(
    tmp_path: Path,
) -> None:
    config = _config("b" * 64)
    artifact = _failed_artifact(
        _case(),
        run_id="failed",
        mode="end_to_end",
        configuration=config,
        reason="provider unavailable",
    )
    assert artifact.execution_error == "provider unavailable"
    assert artifact.retrieval_result is None
    assert artifact.generation_result is None
    assert all(
        metric.status == "error" and metric.score is None for metric in artifact.metrics
    )
    manifest = RagEvalRunManifest(
        run_id="failed",
        mode="end_to_end",
        configuration=config,
        selected_case_ids=[artifact.case_id],
    )
    run_dir = RunRecorder().write(tmp_path, manifest, [artifact])
    ReportWriter().write(run_dir, manifest, [artifact], cases=[_case()])
    report = (run_dir / "summary.md").read_text()
    assert "Execution error: provider unavailable" in report
    assert "No validated generation output was produced" in report


@pytest.mark.asyncio
async def test_generation_failure_keeps_retrieval_and_context_for_scoring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = _case()
    config = _config("b" * 64)
    runner, retrieval, model = _runner()

    async def fail_generation(*args: object, **kwargs: object) -> None:
        raise ValueError("invalid structured answer")

    monkeypatch.setattr(model, "generate", fail_generation)
    mapping = RagEvalChunkMapping(
        dataset_sha256=config.dataset_sha256,
        corpus=config.corpus,
        parser_version="parser-v1",
        splitter_version="splitter-v1",
        anchor_chunk_ids={case.gold_evidence[0].anchor_id: ["canonical-chunk-1"]},
        case_relevant_chunk_ids={case.case_id: ["canonical-chunk-1"]},
    )
    artifact = await runner.run_case(
        case,
        run_id="failed-generation",
        mode="end_to_end",
        configuration=config,
        chunk_mapping=mapping,
    )

    assert retrieval.calls == 1
    assert artifact.execution_error == "ValueError: invalid structured answer"
    assert artifact.candidate_results is not None
    assert artifact.retrieval_result is not None
    assert artifact.packed_context is not None
    assert artifact.generation_result is None
    assert artifact.timings_ms["generation"] >= 0
    assert artifact.checks[0].check == "execution"
    assert artifact.checks[0].status == "failed"
    assert all(
        check.status == "passed"
        for check in artifact.checks
        if check.check
        in {"schema", "scope", "versions", "publication_date", "token_budget"}
    )
    scores = {metric.metric: metric for metric in artifact.metrics}
    assert all(
        scores[name].status == "scored" and scores[name].score == 1
        for name in (
            "candidate_hit_at_k",
            "candidate_mrr",
            "final_hit_at_k",
            "final_mrr",
        )
    )
    assert scores["ragas_faithfulness"].status == "not_applicable"
    assert all(judge.status == "not_applicable" for judge in artifact.judges)

    manifest = RagEvalRunManifest(
        run_id="failed-generation",
        mode="end_to_end",
        configuration=config,
        selected_case_ids=[case.case_id],
    )
    run_dir = RunRecorder().write(tmp_path, manifest, [artifact])
    summary = ReportWriter().write(run_dir, manifest, [artifact], cases=[case])
    assert summary.execution_failures == 1
    assert summary.metric_status_counts["scored"] == 4
    report = (run_dir / "summary.md").read_text()
    assert "invalid structured answer" in report
    assert "canonical-chunk-1" in report
    assert "No validated generation output was produced" in report


@pytest.mark.asyncio
async def test_ma_business_overview_keeps_real_case_evidence_on_generation_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = Path(__file__).resolve().parents[2]
    dataset = DatasetLoader().load(root / "evals/datasets/thesis_rag_gold.jsonl")
    case = next(
        item for item in dataset.cases if item.case_id == "ma_business_overview"
    )
    config = _config(dataset.manifest.content_sha256).model_copy(
        update={"top_k": len(case.gold_evidence)}
    )
    runner, retriever, model = _runner()

    async def retrieve_gold(request):
        excerpts = [
            FilingEvidenceExcerpt(
                rank=rank,
                chunk_id=f"gold:{passage.anchor_id}",
                text=passage.text,
                source=passage.source,
            )
            for rank, passage in enumerate(case.gold_evidence, start=1)
        ]
        bundle = FilingEvidenceBundle(
            request=request,
            parser_version="parser-v1",
            splitter_version="splitter-v1",
            embedding_version="embedding-v1",
            excerpts=excerpts,
        )
        return bundle, excerpts

    async def fail_generation(*args: object, **kwargs: object) -> None:
        raise ValueError("invalid structured answer")

    monkeypatch.setattr(retriever, "retrieve_with_candidates", retrieve_gold)
    monkeypatch.setattr(model, "generate", fail_generation)
    artifact = await runner.run_case(
        case,
        run_id="ma-business-overview-regression",
        mode="end_to_end",
        configuration=config,
    )

    assert artifact.execution_error == "ValueError: invalid structured answer"
    assert artifact.retrieval_result is not None
    assert len(artifact.retrieval_result.excerpts) == 2
    assert artifact.packed_context is not None
    assert len(artifact.packed_context.included_chunk_ids) == 2
    assert "Payment network" in artifact.packed_context.formatted_context
    assert artifact.generation_result is None


@pytest.mark.asyncio
async def test_markdown_report_shows_case_output_evidence_and_grading(
    tmp_path: Path,
) -> None:
    case = _case().model_copy(update={"review_status": "pending_manual_review"})
    config = _config("b" * 64)
    runner, _, _ = _runner()
    artifact = await runner.run_case(
        case, run_id="report", mode="fixed_context", configuration=config
    )
    artifact.metrics.append(
        MetricResult(metric="example_zero", status="scored", score=0)
    )
    artifact.judges = [
        SemanticJudgeResult(
            judge="citation_support",
            status="scored",
            findings=[
                JudgeFinding(
                    field_path="answer.text",
                    verdict="supported",
                    reason="Value and period match E1",
                    evidence_ids=["E1"],
                )
            ],
        )
    ]
    manifest = RagEvalRunManifest(
        run_id="report",
        mode="fixed_context",
        configuration=config,
        selected_case_ids=[case.case_id],
    )
    run_dir = RunRecorder().write(tmp_path, manifest, [artifact])
    ReportWriter().write(run_dir, manifest, [artifact], cases=[case])
    report = (run_dir / "summary.md").read_text()
    assert "NON-BASELINE / UNREVIEWED DATASET RUN" in report
    assert "### ma_revenue_001" in report
    assert "**Reference answer**" in report
    assert "**Answer**" in report
    assert "Evidence IDs: `E1`" in report
    assert "Net Revenue \\| $ \\| 9,277" in report
    assert "| `example_zero` | `scored` | 0.0000 |" in report
    assert (
        "| `citation_support` | `scored` | `answer.text` | `supported` | E1 |" in report
    )


@pytest.mark.asyncio
async def test_markdown_report_shows_candidate_and_final_retrieval_ranks(
    tmp_path: Path,
) -> None:
    case = _case()
    config = _config("b" * 64)
    runner, _, _ = _runner()
    artifact = await runner.run_case(
        case, run_id="ranked", mode="retrieval", configuration=config
    )
    manifest = RagEvalRunManifest(
        run_id="ranked",
        mode="retrieval",
        configuration=config,
        selected_case_ids=[case.case_id],
    )
    run_dir = RunRecorder().write(tmp_path, manifest, [artifact])
    ReportWriter().write(run_dir, manifest, [artifact], cases=[case])
    report = (run_dir / "summary.md").read_text()
    assert "#### Retrieval ranking" in report
    assert "Dense candidates" in report
    assert "Final results" in report
    assert "| 1 | `canonical-chunk-1` | 0.2000 |" in report
    assert "Net Revenue \\| $ \\| 9,277" in report
    assert "No validated generation output was produced" in report

    assert artifact.retrieval_result is not None
    artifact.retrieval_result.ranking_version = "hybrid-rrf-v2-example"
    hybrid = artifact.model_copy(deep=True, update={"run_id": "ranked-hybrid"})
    hybrid_manifest = manifest.model_copy(update={"run_id": "ranked-hybrid"})
    hybrid_dir = RunRecorder().write(tmp_path, hybrid_manifest, [hybrid])
    ReportWriter().write(hybrid_dir, hybrid_manifest, [hybrid], cases=[case])
    hybrid_report = (hybrid_dir / "summary.md").read_text()
    assert "Hybrid candidates" in hybrid_report
    assert "Dense candidates" not in hybrid_report


def test_baseline_delta_requires_same_scored_case_and_variant() -> None:
    first = _failed_artifact(
        _case(),
        run_id="old",
        mode="retrieval",
        configuration=_config("b" * 64),
        reason="original failure",
    )
    first.metrics = [MetricResult(metric="final_mrr", status="scored", score=0.5)]
    second = first.model_copy(deep=True, update={"run_id": "new", "variant": "clean"})
    second.metrics = [MetricResult(metric="final_mrr", status="scored", score=1.0)]
    assert ReportWriter._metric_deltas([second], [first]) == {}
    second.variant = "standard"
    assert ReportWriter._metric_deltas([second], [first]) == {"final_mrr": 0.5}
