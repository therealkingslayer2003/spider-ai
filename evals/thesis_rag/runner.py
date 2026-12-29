"""Run real Thesis RAG services in three explicit evaluation modes."""

from time import perf_counter
from typing import Literal

from app.agents.asset_thesis.rag.analysis import SecFilingAnalyticalGenerator
from app.agents.asset_thesis.rag.context_builder import SecFilingContextBuilder
from app.agents.asset_thesis.rag.retrieval import SecFilingRetrievalService
from app.domain.schemas.thesis_rag import (
    FilingEvidenceBundle,
    FilingEvidenceExcerpt,
    FilingRetrievalRequest,
)
from evals.thesis_rag.evaluation import (
    DeterministicChecks,
    DeterministicRetrievalMetrics,
    RagasEvaluator,
    SemanticJudges,
)
from evals.thesis_rag.models import (
    CheckResult,
    EvalMode,
    RagEvalCase,
    RagEvalChunkMapping,
    RagEvalRunArtifact,
    RagEvalRunConfig,
)


class EvalRunner:
    def __init__(
        self,
        retrieval: SecFilingRetrievalService,
        context_builder: SecFilingContextBuilder,
        generation: SecFilingAnalyticalGenerator,
        checks: DeterministicChecks,
        ragas: RagasEvaluator,
        judges: SemanticJudges,
    ) -> None:
        self._retrieval = retrieval
        self._context_builder = context_builder
        self._generation = generation
        self._checks = checks
        self._ragas = ragas
        self._judges = judges

    async def run_case(
        self,
        case: RagEvalCase,
        *,
        run_id: str,
        mode: EvalMode,
        configuration: RagEvalRunConfig,
        chunk_mapping: RagEvalChunkMapping | None = None,
        variant: Literal["standard", "clean", "noisy"] = "standard",
        distractors: list[FilingEvidenceExcerpt] | None = None,
    ) -> RagEvalRunArtifact:
        if variant not in {"standard", "clean", "noisy"}:
            raise ValueError("Unknown evaluation context variant")
        if variant == "noisy" and (mode != "fixed_context" or not distractors):
            raise ValueError("Noisy context needs fixed gold context and distractors")
        request = FilingRetrievalRequest(
            research_id=f"{run_id}:{case.case_id}",
            question=case.question,
            asset=case.asset,
            issuer_cik=case.issuer_cik,
            as_of=case.as_of,
            corpus=configuration.corpus,
            top_k=configuration.top_k,
        )
        timings: dict[str, float] = {}
        retrieval = None
        fixed = None
        context = None
        generation = None
        generation_error = None
        if mode == "fixed_context":
            fixed = self._fixed_bundle(case, request)
            if variant == "noisy" and distractors:
                existing = {item.chunk_id for item in fixed.excerpts}
                for item in distractors:
                    if (
                        item.chunk_id in existing
                        or item.source.published_at > case.as_of
                    ):
                        raise ValueError("Distractor duplicates gold or violates as_of")
                    fixed.excerpts.append(
                        item.model_copy(update={"rank": len(fixed.excerpts) + 1})
                    )
            evidence = fixed
        else:
            started = perf_counter()
            retrieval, candidates = await self._retrieval.retrieve_with_candidates(
                request
            )
            timings["retrieval"] = (perf_counter() - started) * 1000
            evidence = retrieval
        if mode != "retrieval":
            started = perf_counter()
            context = self._context_builder.build(evidence, task=case.task)
            if variant == "noisy" and distractors:
                assert fixed is not None
                required = {
                    item.chunk_id for item in fixed.excerpts[: len(case.gold_evidence)]
                }
                distractor_ids = {item.chunk_id for item in distractors}
                if not required.issubset(
                    context.included_chunk_ids
                ) or not distractor_ids.intersection(context.included_chunk_ids):
                    raise ValueError(
                        "Noisy context budget removed gold evidence or all distractors"
                    )
            timings["context"] = (perf_counter() - started) * 1000
            started = perf_counter()
            try:
                generation = await self._generation.generate(context, task=case.task)
            except Exception as exc:
                generation_error = f"{type(exc).__name__}: {exc}"
            finally:
                timings["generation"] = (perf_counter() - started) * 1000

        artifact = RagEvalRunArtifact(
            run_id=run_id,
            case_id=case.case_id,
            mode=mode,
            task=case.task,
            request=request,
            configuration=configuration,
            execution_error=generation_error,
            variant=variant,
            candidate_results=candidates if mode != "fixed_context" else None,
            retrieval_result=retrieval,
            fixed_context_bundle=fixed,
            packed_context=context,
            generation_result=generation,
            timings_ms=timings,
        )
        artifact.checks = self._checks.run(artifact, case)
        if generation_error:
            artifact.checks.insert(
                0,
                CheckResult(
                    check="execution", status="failed", reason=generation_error
                ),
            )
        started = perf_counter()
        artifact.metrics = [
            *DeterministicRetrievalMetrics.evaluate(artifact, case, chunk_mapping),
            *await self._ragas.evaluate(artifact, case),
        ]
        artifact.timings_ms["metrics"] = (perf_counter() - started) * 1000
        started = perf_counter()
        artifact.judges = await self._judges.evaluate(artifact)
        artifact.timings_ms["judges"] = (perf_counter() - started) * 1000
        return artifact

    @staticmethod
    def _fixed_bundle(
        case: RagEvalCase, request: FilingRetrievalRequest
    ) -> FilingEvidenceBundle:
        if not case.gold_evidence:
            raise ValueError(
                "Fixed-context mode needs source-verified gold passages; "
                "no passage was supplied"
            )
        return FilingEvidenceBundle(
            request=request,
            parser_version="eval-original-source-v1",
            splitter_version="eval-original-passage-v1",
            embedding_version="eval-no-embedding-v1",
            ranking_version="eval-gold-order-v1",
            excerpts=[
                FilingEvidenceExcerpt(
                    rank=rank,
                    chunk_id=f"gold:{case.case_id}:{passage.anchor_id}",
                    text=passage.text,
                    source=passage.source,
                )
                for rank, passage in enumerate(case.gold_evidence, start=1)
            ],
        )
