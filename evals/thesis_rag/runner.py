"""Run real Thesis RAG services in three explicit evaluation modes."""

from time import perf_counter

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
    RagasEvaluator,
    SemanticJudges,
)
from evals.thesis_rag.models import (
    EvalMode,
    RagEvalCase,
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
        timings: dict[str, float] = {}
        retrieval = None
        fixed = None
        context = None
        generation = None
        if mode == "fixed_context":
            fixed = self._fixed_bundle(case, request)
            evidence = fixed
        else:
            started = perf_counter()
            retrieval = await self._retrieval.retrieve(request)
            timings["retrieval"] = (perf_counter() - started) * 1000
            evidence = retrieval
        if mode != "retrieval":
            started = perf_counter()
            context = self._context_builder.build(evidence, task=case.task)
            timings["context"] = (perf_counter() - started) * 1000
            started = perf_counter()
            generation = await self._generation.generate(context, task=case.task)
            timings["generation"] = (perf_counter() - started) * 1000

        artifact = RagEvalRunArtifact(
            run_id=run_id,
            case_id=case.case_id,
            mode=mode,
            task=case.task,
            request=request,
            configuration=configuration,
            retrieval_result=retrieval,
            fixed_context_bundle=fixed,
            packed_context=context,
            generation_result=generation,
            timings_ms=timings,
            metrics=self._ragas.pending(case, mode),
            judges=self._judges.pending(mode),
        )
        artifact.checks = self._checks.run(artifact)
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
