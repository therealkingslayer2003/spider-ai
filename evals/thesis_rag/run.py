"""Explicit CLI for Thesis RAG execution and optional judge scoring."""

import argparse
import asyncio
import hashlib
import logging
import subprocess
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Literal
from uuid import uuid4

from app.agents.asset_thesis.rag.chroma_index import ChromaFilingVectorIndex
from app.agents.asset_thesis.rag.embeddings import OllamaFilingEmbeddingGenerator
from app.agents.asset_thesis.rag.reranking import (
    HybridFilingCandidateRanker,
    LexicalFilingReranker,
)
from app.agents.asset_thesis.rag.retrieval import SecFilingRetrievalService
from app.api.dependencies import (
    get_filing_analytical_generator,
    get_filing_context_builder,
)
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.domain.schemas.thesis_rag import (
    FilingCorpusVersion,
    FilingEvidenceExcerpt,
    FilingRetrievalRequest,
)
from app.infrastructure.db.database import Database
from app.infrastructure.db.filing_metadata_repository import SqlFilingMetadataRepository
from app.llm.tokenization import NomicTokenCounter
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
    RagasEvaluator,
    SemanticJudges,
)
from evals.thesis_rag.models import (
    CheckResult,
    EvalMode,
    MetricResult,
    RagEvalCase,
    RagEvalChunkMapping,
    RagEvalRunArtifact,
    RagEvalRunConfig,
    RagEvalRunManifest,
    RagEvalSummary,
    SemanticJudgeResult,
)
from evals.thesis_rag.noise import distractors_for, load_noise_variants
from evals.thesis_rag.ragas_llm import ProjectRagasLLM
from evals.thesis_rag.reporting import ReportWriter, RunRecorder
from evals.thesis_rag.runner import EvalRunner

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RunOutcome:
    exit_code: int
    run_dir: Path | None = None
    summary: RagEvalSummary | None = None


def _failed_artifact(
    case: RagEvalCase,
    *,
    run_id: str,
    mode: EvalMode,
    configuration: RagEvalRunConfig,
    reason: str,
    variant: Literal["standard", "clean", "noisy"] = "standard",
) -> RagEvalRunArtifact:
    request = FilingRetrievalRequest(
        research_id=f"{run_id}:{case.case_id}",
        question=case.question,
        asset=case.asset,
        issuer_cik=case.issuer_cik,
        as_of=case.as_of,
        corpus=configuration.corpus,
        top_k=configuration.top_k,
    )
    names = (
        "candidate_hit_at_k",
        "candidate_mrr",
        "final_hit_at_k",
        "final_mrr",
        *RAGAS_METRICS,
    )
    judge_names: tuple[Literal["citation_support", "facts_vs_interpretations"], ...] = (
        "citation_support",
        "facts_vs_interpretations",
    )
    return RagEvalRunArtifact(
        run_id=run_id,
        case_id=case.case_id,
        mode=mode,
        variant=variant,
        task=case.task,
        request=request,
        configuration=configuration,
        execution_error=reason,
        checks=[CheckResult(check="execution", status="failed", reason=reason)],
        metrics=[
            MetricResult(metric=name, status="error", reason=reason) for name in names
        ],
        judges=[
            SemanticJudgeResult(judge=name, status="error", reason=reason)
            for name in judge_names
        ]
        if mode != "retrieval"
        else [],
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, type=Path, help="gold JSONL path")
    parser.add_argument(
        "--manifest", type=Path, help="defaults to dataset.manifest.json"
    )
    parser.add_argument(
        "--mode",
        choices=("retrieval", "fixed_context", "end_to_end"),
        default="retrieval",
    )
    parser.add_argument("--case", action="append", dest="case_ids")
    parser.add_argument("--include-pending", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument(
        "--output", type=Path, help="parent directory for run artifacts"
    )
    parser.add_argument("--db-path", type=Path, help="prepared eval SQL database")
    parser.add_argument("--chroma-path", type=Path, help="prepared eval Chroma index")
    parser.add_argument("--corpus-id")
    parser.add_argument("--index-version")
    parser.add_argument("--top-k", type=int)
    parser.add_argument(
        "--chunk-mapping", type=Path, help="reviewed map for this exact index"
    )
    parser.add_argument(
        "--noise-variants",
        type=Path,
        help="run curated clean/noisy fixed-context pairs",
    )
    parser.add_argument("--judge-model", help="separate judge model")
    parser.add_argument("--judge-base-url", help="separate judge endpoint")
    parser.add_argument("--baseline", type=Path, help="compatible prior run directory")
    return parser


def _code_revision() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None


async def execute_from_args(args: argparse.Namespace) -> RunOutcome:
    loader = DatasetLoader()
    dataset = loader.load(args.dataset, manifest_path=args.manifest)
    selected = loader.select(
        dataset, case_ids=args.case_ids, include_pending=args.include_pending
    )
    if args.validate_only:
        print(
            f"Validated {len(dataset.cases)} cases; selected {len(selected)} "
            f"from {dataset.manifest.dataset_version}"
        )
        return RunOutcome(exit_code=0)
    noise_variants = None
    noise_digest = None
    if args.noise_variants:
        if args.mode != "fixed_context":
            raise ValueError("Noise variants require --mode fixed_context")
        noise_variants, noise_digest = load_noise_variants(args.noise_variants, dataset)
        selected = [
            case
            for case in selected
            if case.case_id in noise_variants.distractor_anchor_ids
        ]
    required = {
        "--output": args.output,
        "--db-path": args.db_path,
        "--chroma-path": args.chroma_path,
        "--corpus-id": args.corpus_id,
        "--index-version": args.index_version,
    }
    missing = [name for name, value in required.items() if value is None]
    if missing:
        raise ValueError(f"Execution requires {', '.join(missing)}")
    if not selected:
        raise ValueError("No approved cases selected; review gold data first")
    settings = get_settings()
    if not args.db_path.is_file() or not args.chroma_path.is_dir():
        raise ValueError("Execution needs prepared eval SQL and Chroma stores")
    if (
        args.db_path.resolve() == settings.spider_ai_db_path.resolve()
        or args.chroma_path.resolve() == settings.spider_ai_chroma_path.resolve()
    ):
        raise ValueError("Evaluation stores must be separate from application stores")
    judge_settings = get_eval_settings()
    mapping_sha256 = (
        hashlib.sha256(args.chunk_mapping.read_bytes()).hexdigest()
        if args.chunk_mapping
        else None
    )
    top_k = (
        args.top_k if args.top_k is not None else settings.thesis_rag_retrieval_top_k
    )
    if top_k <= 0:
        raise ValueError("--top-k must be positive")
    run_id = uuid4().hex
    corpus = FilingCorpusVersion(
        corpus_id=args.corpus_id, index_version=args.index_version
    )
    counter = NomicTokenCounter(settings.thesis_rag_tokenizer_cache_path)
    embeddings = OllamaFilingEmbeddingGenerator(
        model=settings.ollama_embedding_model,
        base_url=settings.ollama_base_url,
        model_revision=settings.ollama_embedding_model_revision,
        batch_size=settings.ollama_embedding_batch_size,
        max_input_chars=settings.ollama_embedding_max_input_chars,
        max_input_tokens=settings.ollama_embedding_max_input_tokens,
        token_counter=counter,
    )
    reranker = (
        LexicalFilingReranker(
            dense_weight=settings.thesis_rag_retrieval_dense_weight,
            numeric_table_bonus=(
                settings.thesis_rag_retrieval_numeric_table_bonus
                if settings.thesis_rag_retrieval_hybrid_enabled
                else 0.0
            ),
        )
        if settings.thesis_rag_retrieval_rerank_enabled
        else None
    )
    hybrid_ranker = (
        HybridFilingCandidateRanker(
            lexical_k=settings.thesis_rag_retrieval_lexical_k,
            dense_weight=settings.thesis_rag_retrieval_fusion_dense_weight,
            rrf_k=settings.thesis_rag_retrieval_fusion_rrf_k,
            facet_diversity=settings.thesis_rag_retrieval_facet_diversity_enabled,
        )
        if settings.thesis_rag_retrieval_hybrid_enabled
        else None
    )
    ranking_version = (
        "+".join(item.version for item in (hybrid_ranker, reranker) if item is not None)
        or "dense-v1"
    )
    configuration = RagEvalRunConfig(
        dataset_version=dataset.manifest.dataset_version,
        dataset_sha256=dataset.manifest.content_sha256,
        corpus=corpus,
        top_k=top_k,
        generation_model=settings.ollama_chat_model,
        judge_model=args.judge_model or judge_settings.eval_thesis_rag_model,
        judge_base_url=(
            args.judge_base_url
            or judge_settings.eval_thesis_rag_base_url
            or settings.ollama_base_url
        ),
        code_revision=_code_revision(),
        ragas_version=version("ragas"),
        settings={
            "embedding_model": settings.ollama_embedding_model,
            "embedding_version": embeddings.version,
            "ranking_version": ranking_version,
            "candidate_k": str(settings.thesis_rag_retrieval_candidate_k),
            "dense_weight": str(settings.thesis_rag_retrieval_dense_weight),
            "numeric_table_bonus": str(
                settings.thesis_rag_retrieval_numeric_table_bonus
                if settings.thesis_rag_retrieval_hybrid_enabled
                else 0.0
            ),
            "hybrid_enabled": str(settings.thesis_rag_retrieval_hybrid_enabled),
            "facet_diversity_enabled": str(
                settings.thesis_rag_retrieval_facet_diversity_enabled
            ),
            "lexical_k": str(settings.thesis_rag_retrieval_lexical_k),
            "fusion_dense_weight": str(
                settings.thesis_rag_retrieval_fusion_dense_weight
            ),
            "fusion_rrf_k": str(settings.thesis_rag_retrieval_fusion_rrf_k),
            "chat_context_window": str(settings.ollama_num_ctx),
            "chat_temperature": str(settings.ollama_temperature),
            "judge_temperature": "0",
            "ragas_metric_set": ",".join(RAGAS_METRICS),
            "judge_timeout_seconds": str(judge_settings.eval_rag_timeout_seconds),
            "context_precision_per_chunk_timeout_seconds": str(
                judge_settings.eval_rag_context_precision_per_chunk_timeout_seconds
            ),
            "factual_timeout_seconds": str(
                judge_settings.eval_rag_factual_timeout_seconds
            ),
            "judge_retries": str(judge_settings.eval_rag_retries),
            "judge_concurrency": str(judge_settings.eval_rag_concurrency),
            "judge_num_ctx": str(judge_settings.eval_thesis_rag_num_ctx),
            "judge_num_predict": str(judge_settings.eval_thesis_rag_num_predict),
            "judge_reasoning": str(judge_settings.eval_thesis_rag_reasoning),
            "factual_correctness_input_version": FACTUAL_CORRECTNESS_INPUT_VERSION,
            "context_recall_reference_version": CONTEXT_RECALL_REFERENCE_VERSION,
            "context_precision_prompt_version": CONTEXT_PRECISION_PROMPT_VERSION,
            "context_precision_reference_version": CONTEXT_PRECISION_REFERENCE_VERSION,
            "context_recall_prompt_version": CONTEXT_RECALL_PROMPT_VERSION,
            "factual_decomposition_prompt_version": (
                FACTUAL_DECOMPOSITION_PROMPT_VERSION
            ),
            "statement_generator_prompt_version": (STATEMENT_GENERATOR_PROMPT_VERSION),
            "nli_alignment_version": NLI_ALIGNMENT_VERSION,
            **({"chunk_mapping_sha256": mapping_sha256} if mapping_sha256 else {}),
            **({"noise_variant_digest": noise_digest} if noise_digest else {}),
        },
    )
    manifest = RagEvalRunManifest(
        run_id=run_id,
        mode=args.mode,
        configuration=configuration,
        selected_case_ids=[case.case_id for case in selected],
    )
    if args.baseline:
        manifest.baseline_run_id = ReportWriter.baseline_id(manifest, args.baseline)
    database = Database(args.db_path)
    try:
        metadata = SqlFilingMetadataRepository(database)
        ready = await metadata.get_ready_manifest(corpus.corpus_id)
        if ready is None or ready.index_version != corpus.index_version:
            raise ValueError(
                "Selected eval corpus is missing or not ready at this index"
            )
        if any(
            case.asset.upper() != ready.asset.upper()
            or case.issuer_cik != ready.issuer_cik
            or case.as_of != ready.as_of
            for case in selected
        ):
            raise ValueError("All selected cases must match the prepared corpus scope")
        mapping = None
        if args.chunk_mapping:
            mapping = RagEvalChunkMapping.model_validate_json(
                args.chunk_mapping.read_text(encoding="utf-8")
            )
            indexed_ids = await metadata.get_indexed_chunk_ids(corpus.corpus_id)
            indexed_chunks = await metadata.get_chunks(indexed_ids)
            validate_chunk_mapping(
                dataset, mapping, ready, indexed_chunks, cases=selected
            )
        judge_client = (
            EvalOllamaClient(
                model=configuration.judge_model,
                base_url=configuration.judge_base_url,
                num_ctx=judge_settings.eval_thesis_rag_num_ctx,
                num_predict=judge_settings.eval_thesis_rag_num_predict,
                reasoning=judge_settings.eval_thesis_rag_reasoning,
            )
            if configuration.judge_model and configuration.judge_base_url
            else None
        )
        runner = EvalRunner(
            SecFilingRetrievalService(
                metadata,
                embeddings,
                ChromaFilingVectorIndex(args.chroma_path),
                reranker=reranker,
                candidate_k=settings.thesis_rag_retrieval_candidate_k,
                hybrid_ranker=hybrid_ranker,
            ),
            get_filing_context_builder(),
            get_filing_analytical_generator(),
            DeterministicChecks(),
            RagasEvaluator(
                ProjectRagasLLM(judge_client) if judge_client else None,
                timeout_seconds=judge_settings.eval_rag_timeout_seconds,
                context_precision_per_chunk_timeout_seconds=(
                    judge_settings.eval_rag_context_precision_per_chunk_timeout_seconds
                ),
                factual_timeout_seconds=judge_settings.eval_rag_factual_timeout_seconds,
                retries=judge_settings.eval_rag_retries,
                concurrency=judge_settings.eval_rag_concurrency,
            ),
            SemanticJudges(
                model=configuration.judge_model,
                base_url=configuration.judge_base_url,
                client=judge_client,
                timeout_seconds=judge_settings.eval_rag_timeout_seconds,
                retries=judge_settings.eval_rag_retries,
            ),
        )
        artifacts: list[RagEvalRunArtifact] = []
        for case in selected:
            variants: list[
                tuple[
                    Literal["standard", "clean", "noisy"],
                    list[FilingEvidenceExcerpt] | None,
                ]
            ] = (
                [("standard", None)]
                if noise_variants is None
                else [
                    ("clean", None),
                    ("noisy", distractors_for(case, dataset, noise_variants)),
                ]
            )
            for variant, distractors in variants:
                try:
                    artifact = await runner.run_case(
                        case,
                        run_id=run_id,
                        mode=args.mode,
                        configuration=configuration,
                        chunk_mapping=mapping,
                        variant=variant,
                        distractors=distractors,
                    )
                    if artifact.execution_error:
                        logger.error(
                            "thesis_rag.eval.case_failed case_id=%s variant=%s "
                            "stage=generation reason=%s",
                            case.case_id,
                            variant,
                            artifact.execution_error,
                        )
                    artifacts.append(artifact)
                except Exception as exc:
                    reason = f"{type(exc).__name__}: {exc}"
                    logger.error(
                        "thesis_rag.eval.case_failed case_id=%s variant=%s reason=%s",
                        case.case_id,
                        variant,
                        reason,
                    )
                    artifacts.append(
                        _failed_artifact(
                            case,
                            run_id=run_id,
                            mode=args.mode,
                            configuration=configuration,
                            reason=reason,
                            variant=variant,
                        )
                    )
    finally:
        await database.close()
    run_dir = RunRecorder().write(args.output, manifest, artifacts)
    summary = ReportWriter().write(
        run_dir, manifest, artifacts, baseline_dir=args.baseline, cases=selected
    )
    print(
        f"Wrote {summary.case_count} cases to {run_dir}; "
        f"check_failures={summary.check_failures}; "
        f"execution_failures={summary.execution_failures}; "
        f"metrics_scored={summary.metric_status_counts['scored']}"
    )
    print(f"Markdown report: {run_dir / 'summary.md'}")
    return RunOutcome(
        exit_code=1 if summary.execution_failures else 0,
        run_dir=run_dir,
        summary=summary,
    )


async def run_from_args(args: argparse.Namespace) -> int:
    """Preserve the low-level CLI's exit-code interface."""
    return (await execute_from_args(args)).exit_code


def main() -> int:
    configure_logging()
    return asyncio.run(run_from_args(build_parser().parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
