"""Explicit CLI for the stage-one Thesis RAG evaluation harness."""

import argparse
import asyncio
import subprocess
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from app.agents.asset_thesis.rag.chroma_index import ChromaFilingVectorIndex
from app.agents.asset_thesis.rag.embeddings import OllamaFilingEmbeddingGenerator
from app.agents.asset_thesis.rag.reranking import LexicalFilingReranker
from app.agents.asset_thesis.rag.retrieval import SecFilingRetrievalService
from app.api.dependencies import (
    get_filing_analytical_generator,
    get_filing_context_builder,
)
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.domain.schemas.thesis_rag import FilingCorpusVersion
from app.infrastructure.db.database import Database
from app.infrastructure.db.filing_metadata_repository import SqlFilingMetadataRepository
from app.llm.tokenization import NomicTokenCounter
from evals.asset_snapshot.config import get_eval_settings
from evals.thesis_rag.dataset import DatasetLoader
from evals.thesis_rag.evaluation import (
    DeterministicChecks,
    RagasEvaluator,
    SemanticJudges,
)
from evals.thesis_rag.models import (
    RagEvalRunConfig,
    RagEvalRunManifest,
)
from evals.thesis_rag.reporting import ReportWriter, RunRecorder
from evals.thesis_rag.runner import EvalRunner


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
    parser.add_argument("--judge-model", help="separate judge model (stage 3)")
    parser.add_argument("--judge-base-url", help="separate judge endpoint (stage 3)")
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


async def run_from_args(args: argparse.Namespace) -> int:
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
        return 0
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
        LexicalFilingReranker()
        if settings.thesis_rag_retrieval_rerank_enabled
        else None
    )
    configuration = RagEvalRunConfig(
        dataset_version=dataset.manifest.dataset_version,
        dataset_sha256=dataset.manifest.content_sha256,
        corpus=corpus,
        top_k=top_k,
        generation_model=settings.ollama_chat_model,
        judge_model=args.judge_model or judge_settings.eval_judge_model,
        judge_base_url=args.judge_base_url or judge_settings.eval_judge_base_url,
        code_revision=_code_revision(),
        ragas_version=version("ragas"),
        settings={
            "embedding_model": settings.ollama_embedding_model,
            "embedding_version": embeddings.version,
            "ranking_version": reranker.version if reranker else "dense-v1",
            "candidate_k": str(settings.thesis_rag_retrieval_candidate_k),
            "chat_context_window": str(settings.ollama_num_ctx),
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
        runner = EvalRunner(
            SecFilingRetrievalService(
                SqlFilingMetadataRepository(database),
                embeddings,
                ChromaFilingVectorIndex(args.chroma_path),
                reranker=reranker,
                candidate_k=settings.thesis_rag_retrieval_candidate_k,
            ),
            get_filing_context_builder(),
            get_filing_analytical_generator(),
            DeterministicChecks(),
            RagasEvaluator(),
            SemanticJudges(
                model=configuration.judge_model,
                base_url=configuration.judge_base_url,
            ),
        )
        artifacts = [
            await runner.run_case(
                case, run_id=run_id, mode=args.mode, configuration=configuration
            )
            for case in selected
        ]
    finally:
        await database.close()
    run_dir = RunRecorder().write(args.output, manifest, artifacts)
    summary = ReportWriter().write(
        run_dir, manifest, artifacts, baseline_dir=args.baseline
    )
    print(
        f"Wrote {summary.case_count} cases to {run_dir}; "
        f"structural_check_failures={summary.check_failures}; "
        "metric scoring awaits stage 3"
    )
    return 0


def main() -> int:
    configure_logging()
    return asyncio.run(run_from_args(build_parser().parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
