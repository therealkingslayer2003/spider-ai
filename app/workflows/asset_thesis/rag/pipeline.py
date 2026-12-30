"""Small independent coordinator retaining all three RAG stage outputs."""

from app.filings.observability import rag_run
from app.filings.retrieval import SecFilingRetrievalService
from app.filings.schemas import FilingRetrievalRequest
from app.workflows.asset_thesis.prompts.filing import AnalysisTask
from app.workflows.asset_thesis.rag.analysis import SecFilingAnalyticalGenerator
from app.workflows.asset_thesis.rag.answer_context import FilingAnswerContextBuilder
from app.workflows.asset_thesis.rag.schemas import FilingRagRun


class SecFilingRagPipeline:
    def __init__(
        self,
        retrieval: SecFilingRetrievalService,
        context_builder: FilingAnswerContextBuilder,
        generation: SecFilingAnalyticalGenerator,
    ) -> None:
        self._retrieval = retrieval
        self._context_builder = context_builder
        self._generation = generation

    async def run(
        self, request: FilingRetrievalRequest, *, task: AnalysisTask = "answer"
    ) -> FilingRagRun:
        with rag_run(request.research_id):
            retrieved = await self._retrieval.retrieve(request)
            context = self._context_builder.build(retrieved, task=task)
            generated = await self._generation.generate(context, task=task)
            return FilingRagRun(
                retrieval=retrieved,
                context=context,
                generation=generated,
            )
