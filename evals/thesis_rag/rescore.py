"""Rescore saved Thesis RAG artifacts without retrieval or generation."""

import argparse
import asyncio
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.infrastructure.db.database import Database
from app.infrastructure.db.filing_metadata_repository import SqlFilingMetadataRepository
from evals.asset_snapshot.config import get_eval_settings
from evals.asset_snapshot.eval_llm import EvalOllamaClient
from evals.thesis_rag.dataset import DatasetLoader, validate_chunk_mapping
from evals.thesis_rag.evaluation import (
    CONTEXT_PRECISION_PROMPT_VERSION,
    CONTEXT_PRECISION_REFERENCE_VERSION,
    CONTEXT_RECALL_PROMPT_VERSION,
    CONTEXT_RECALL_REFERENCE_VERSION,
    FACTUAL_CORRECTNESS_INPUT_VERSION,
    FACTUAL_DECOMPOSITION_PROMPT_VERSION,
    NLI_ALIGNMENT_VERSION,
    RAGAS_METRICS,
    STATEMENT_GENERATOR_PROMPT_VERSION,
    DeterministicChecks,
    DeterministicRetrievalMetrics,
    RagasEvaluator,
    SemanticJudges,
)
from evals.thesis_rag.models import (
    JUDGE_RUBRIC_VERSION,
    RagEvalChunkMapping,
    RagEvalRunManifest,
)
from evals.thesis_rag.ragas_llm import ProjectRagasLLM
from evals.thesis_rag.reporting import ReportWriter, RunRecorder
from evals.thesis_rag.run import _code_revision


async def rescore(
    *,
    source_run: Path,
    dataset_path: Path,
    output: Path,
    mapping_path: Path | None = None,
    db_path: Path | None = None,
    judge_model: str | None = None,
    judge_base_url: str | None = None,
) -> Path:
    dataset = DatasetLoader().load(dataset_path)
    original, artifacts = ReportWriter._load_baseline(source_run)
    if original.configuration.dataset_sha256 != dataset.manifest.content_sha256:
        raise ValueError("Saved run belongs to another gold dataset")
    cases = {case.case_id: case for case in dataset.cases}
    if set(original.selected_case_ids) != {artifact.case_id for artifact in artifacts}:
        raise ValueError("Saved run case set is incomplete")
    mapping = (
        RagEvalChunkMapping.model_validate_json(
            mapping_path.read_text(encoding="utf-8")
        )
        if mapping_path
        else None
    )
    if mapping is not None:
        if db_path is None:
            raise ValueError(
                "Rescoring a chunk map requires --db-path for index validation"
            )
        database = Database(db_path)
        try:
            metadata = SqlFilingMetadataRepository(database)
            ready = await metadata.get_ready_manifest(
                original.configuration.corpus.corpus_id
            )
            if ready is None:
                raise ValueError(
                    "Saved corpus is no longer ready in the eval SQL store"
                )
            ids = await metadata.get_indexed_chunk_ids(ready.corpus_id)
            chunks = await metadata.get_chunks(ids)
            validate_chunk_mapping(
                dataset,
                mapping,
                ready,
                chunks,
                cases=[cases[case_id] for case_id in original.selected_case_ids],
            )
        finally:
            await database.close()
    settings = get_eval_settings()
    model = judge_model or settings.eval_thesis_rag_model
    base_url = (
        judge_base_url
        or settings.eval_thesis_rag_base_url
        or get_settings().ollama_base_url
    )
    client = (
        EvalOllamaClient(
            model=model,
            base_url=base_url,
            num_ctx=settings.eval_thesis_rag_num_ctx,
            num_predict=settings.eval_thesis_rag_num_predict,
            reasoning=settings.eval_thesis_rag_reasoning,
        )
        if model and base_url
        else None
    )
    ragas = RagasEvaluator(
        ProjectRagasLLM(client) if client else None,
        timeout_seconds=settings.eval_rag_timeout_seconds,
        context_precision_per_chunk_timeout_seconds=(
            settings.eval_rag_context_precision_per_chunk_timeout_seconds
        ),
        factual_timeout_seconds=settings.eval_rag_factual_timeout_seconds,
        retries=settings.eval_rag_retries,
        concurrency=settings.eval_rag_concurrency,
    )
    judges = SemanticJudges(
        model=model,
        base_url=base_url,
        client=client,
        timeout_seconds=settings.eval_rag_timeout_seconds,
        retries=settings.eval_rag_retries,
    )
    run_id = uuid4().hex
    config = original.configuration.model_copy(
        update={
            "judge_model": model,
            "judge_base_url": base_url,
            "ragas_version": version("ragas"),
            "rubric_version": JUDGE_RUBRIC_VERSION,
            "code_revision": _code_revision(),
            "settings": {
                **{
                    key: value
                    for key, value in original.configuration.settings.items()
                    if key != "noise_timeout_seconds"
                },
                "ragas_metric_set": ",".join(RAGAS_METRICS),
                "judge_num_ctx": str(settings.eval_thesis_rag_num_ctx),
                "judge_num_predict": str(settings.eval_thesis_rag_num_predict),
                "judge_reasoning": str(settings.eval_thesis_rag_reasoning),
                "factual_correctness_input_version": (
                    FACTUAL_CORRECTNESS_INPUT_VERSION
                ),
                "context_recall_reference_version": CONTEXT_RECALL_REFERENCE_VERSION,
                "context_precision_prompt_version": CONTEXT_PRECISION_PROMPT_VERSION,
                "context_precision_reference_version": (
                    CONTEXT_PRECISION_REFERENCE_VERSION
                ),
                "context_recall_prompt_version": CONTEXT_RECALL_PROMPT_VERSION,
                "factual_decomposition_prompt_version": (
                    FACTUAL_DECOMPOSITION_PROMPT_VERSION
                ),
                "statement_generator_prompt_version": (
                    STATEMENT_GENERATOR_PROMPT_VERSION
                ),
                "nli_alignment_version": NLI_ALIGNMENT_VERSION,
                "context_precision_per_chunk_timeout_seconds": str(
                    settings.eval_rag_context_precision_per_chunk_timeout_seconds
                ),
                "factual_timeout_seconds": str(
                    settings.eval_rag_factual_timeout_seconds
                ),
            },
        }
    )
    rescored = []
    for artifact in artifacts:
        case = cases[artifact.case_id]
        refreshed = artifact.model_copy(
            deep=True,
            update={
                "run_id": run_id,
                "configuration": config,
            },
        )
        if refreshed.execution_error is not None:
            rescored.append(refreshed)
            continue
        refreshed.checks = DeterministicChecks.run(refreshed, case)
        started = perf_counter()
        refreshed.metrics = [
            *DeterministicRetrievalMetrics.evaluate(refreshed, case, mapping),
            *await ragas.evaluate(refreshed, case),
        ]
        refreshed.timings_ms["metrics"] = (perf_counter() - started) * 1000
        started = perf_counter()
        refreshed.judges = await judges.evaluate(refreshed)
        refreshed.timings_ms["judges"] = (perf_counter() - started) * 1000
        rescored.append(refreshed)
    manifest = RagEvalRunManifest(
        run_id=run_id,
        mode=original.mode,
        configuration=config,
        selected_case_ids=original.selected_case_ids,
    )
    run_dir = RunRecorder().write(output, manifest, rescored)
    ReportWriter().write(
        run_dir,
        manifest,
        rescored,
        cases=[cases[case_id] for case_id in original.selected_case_ids],
    )
    return run_dir


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-run", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chunk-mapping", type=Path)
    parser.add_argument(
        "--db-path", type=Path, help="eval SQL store for map validation"
    )
    parser.add_argument("--judge-model")
    parser.add_argument("--judge-base-url")
    args = parser.parse_args()
    configure_logging()
    run_dir = asyncio.run(
        rescore(
            source_run=args.source_run,
            dataset_path=args.dataset,
            output=args.output,
            mapping_path=args.chunk_mapping,
            db_path=args.db_path,
            judge_model=args.judge_model,
            judge_base_url=args.judge_base_url,
        )
    )
    print(f"Markdown report: {run_dir / 'summary.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
