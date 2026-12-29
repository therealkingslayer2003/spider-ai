"""Isolated, checkpointable SEC filing preparation and research workflow.

The caller selects and stores document versions before invoking this graph.
Only references and bounded stage results enter checkpoint state; original HTML
and vectors remain in their respective stores.
"""

from datetime import datetime
from typing import Any, TypedDict, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.agents.asset_thesis.rag.analysis import SecFilingAnalyticalGenerator
from app.agents.asset_thesis.rag.capabilities import (
    FilingMetadataRepository,
    RawFilingStore,
)
from app.agents.asset_thesis.rag.context_builder import SecFilingContextBuilder
from app.agents.asset_thesis.rag.observability import rag_run
from app.agents.asset_thesis.rag.retrieval import SecFilingRetrievalService
from app.agents.asset_thesis.rag.services import SecFilingIngestionService
from app.domain.schemas.thesis_rag import (
    FilingCorpusManifest,
    FilingCorpusVersion,
    FilingDocumentVersion,
    FilingEvidenceBundle,
    FilingPackedContext,
    FilingRetrievalRequest,
)
from app.llm.prompts.thesis_filing_prompt_builder import AnalysisTask


class FilingRagGraphState(TypedDict, total=False):
    asset: str
    issuer_cik: str
    research_id: str
    as_of: datetime
    selected_documents: list[dict[str, str]]
    question: str
    top_k: int
    task: AnalysisTask
    corpus: dict[str, Any]
    retrieval: dict[str, Any]
    context: dict[str, Any]
    generation: dict[str, Any]


class SecFilingRagGraph:
    """Compiled isolated graph; production Thesis routing is a later step."""

    def __init__(
        self,
        ingestion: SecFilingIngestionService,
        retrieval: SecFilingRetrievalService,
        context_builder: SecFilingContextBuilder,
        generation: SecFilingAnalyticalGenerator,
        metadata: FilingMetadataRepository,
        raw_store: RawFilingStore,
        *,
        checkpointer: BaseCheckpointSaver | None = None,
    ) -> None:
        self._ingestion = ingestion
        self._retrieval = retrieval
        self._context_builder = context_builder
        self._generation = generation
        self._metadata = metadata
        self._raw_store = raw_store
        workflow = StateGraph(FilingRagGraphState)
        workflow.add_node("prepare_corpus", self.prepare_corpus)
        workflow.add_node("retrieve", self.retrieve)
        workflow.add_node("build_context", self.build_context)
        workflow.add_node("generate", self.generate)
        workflow.add_edge(START, "prepare_corpus")
        workflow.add_edge("prepare_corpus", "retrieve")
        workflow.add_edge("retrieve", "build_context")
        workflow.add_edge("build_context", "generate")
        workflow.add_edge("generate", END)
        self.graph = workflow.compile(checkpointer=checkpointer)

    async def ainvoke(
        self,
        state: FilingRagGraphState | None,
        *,
        config: RunnableConfig | None = None,
    ) -> FilingRagGraphState:
        # Checkpointers persist plain data, not arbitrary Pydantic instances.
        if state is not None:
            state = {
                **state,
                "selected_documents": [
                    FilingDocumentVersion.model_validate(version).model_dump(
                        mode="json"
                    )
                    for version in state["selected_documents"]
                ],
            }
        return cast(FilingRagGraphState, await self.graph.ainvoke(state, config=config))

    async def prepare_corpus(self, state: FilingRagGraphState) -> FilingRagGraphState:
        with rag_run(state["research_id"]):
            selection = []
            for selected in state["selected_documents"]:
                version = FilingDocumentVersion.model_validate(selected)
                document = await self._metadata.get_document(version)
                if (
                    document is None
                    or document.content_sha256 != version.content_sha256
                ):
                    raise ValueError("Selected filing document version is unavailable")
                if document.issuer_cik != state["issuer_cik"]:
                    raise ValueError("Selected filing document has another issuer")
                selection.append((document, await self._raw_store.read(version)))
            corpus = await self._ingestion.ingest_documents(
                asset=state["asset"], as_of=state["as_of"], documents=selection
            )
            if corpus.status != "ready" or corpus.issuer_cik != state["issuer_cik"]:
                raise ValueError("Prepared filing corpus does not match issuer")
            return {"corpus": corpus.model_dump(mode="json")}

    async def retrieve(self, state: FilingRagGraphState) -> FilingRagGraphState:
        corpus = FilingCorpusManifest.model_validate(state["corpus"])
        if corpus.index_version is None:
            raise ValueError("Prepared corpus has no index version")
        request = FilingRetrievalRequest(
            research_id=state["research_id"],
            question=state["question"],
            asset=state["asset"],
            issuer_cik=state["issuer_cik"],
            as_of=state["as_of"],
            corpus=FilingCorpusVersion(
                corpus_id=corpus.corpus_id, index_version=corpus.index_version
            ),
            top_k=state["top_k"],
        )
        result = await self._retrieval.retrieve(request)
        return {"retrieval": result.model_dump(mode="json")}

    async def build_context(self, state: FilingRagGraphState) -> FilingRagGraphState:
        retrieval = FilingEvidenceBundle.model_validate(state["retrieval"])
        context = self._context_builder.build(retrieval, task=state["task"])
        return {"context": context.model_dump(mode="json")}

    async def generate(self, state: FilingRagGraphState) -> FilingRagGraphState:
        context = FilingPackedContext.model_validate(state["context"])
        result = await self._generation.generate(context, task=state["task"])
        return {"generation": result.model_dump(mode="json")}
