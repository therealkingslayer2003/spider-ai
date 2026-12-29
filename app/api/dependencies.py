import logging
from datetime import timedelta
from functools import cache

from fastapi import Depends

from app.agents.asset_snapshot.router.graph import AssetSnapshotRouterGraph
from app.agents.asset_snapshot.runner import AssetSnapshotGraphRunner
from app.agents.asset_snapshot.stock.graph import StockSnapshotSubgraph
from app.agents.asset_snapshot.tools import (
    CompanyFundamentalsTool,
    CompanyPeersTool,
    CompanyProfileTool,
)
from app.agents.asset_thesis.catalysts import ThesisCatalystsGraph
from app.agents.asset_thesis.consensus import THESIS_METHOD_VERSION
from app.agents.asset_thesis.consensus.freshness import FreshnessPolicy
from app.agents.asset_thesis.consensus.guidance import ThesisGuidanceService
from app.agents.asset_thesis.consensus.stances import StancePolicy
from app.agents.asset_thesis.data_preparation import ThesisDataPreparationGraph
from app.agents.asset_thesis.data_preparation.expectations import ExpectationsPolicy
from app.agents.asset_thesis.data_preparation.tools import (
    CompanyFactsTool,
    ExpectationsTool,
    MarketDataTool,
)
from app.agents.asset_thesis.economic.data import FinancialHistoryTool, PeersTool
from app.agents.asset_thesis.economic.filings import RecentFilingsReader
from app.agents.asset_thesis.economic.graph import EconomicThesisGraph, PassageLimits
from app.agents.asset_thesis.economic.label import LabelPolicy
from app.agents.asset_thesis.generation import GenerationPolicy
from app.agents.asset_thesis.graph import AssetThesisGraph
from app.agents.asset_thesis.overview import ThesisAssetOverviewGraph
from app.agents.asset_thesis.rag.analysis import SecFilingAnalyticalGenerator
from app.agents.asset_thesis.rag.chroma_index import ChromaFilingVectorIndex
from app.agents.asset_thesis.rag.context_builder import SecFilingContextBuilder
from app.agents.asset_thesis.rag.contextualizer import FilingChunkContextualizer
from app.agents.asset_thesis.rag.corpus_selector import SecFilingCorpusSelector
from app.agents.asset_thesis.rag.embeddings import (
    OllamaFilingEmbeddingGenerator,
    build_filing_embeddings,
)
from app.agents.asset_thesis.rag.html_parser import SecHtmlFilingParser
from app.agents.asset_thesis.rag.pipeline import SecFilingRagPipeline
from app.agents.asset_thesis.rag.raw_store import FileRawFilingStore
from app.agents.asset_thesis.rag.reranking import (
    HybridFilingCandidateRanker,
    LexicalFilingReranker,
)
from app.agents.asset_thesis.rag.services import (
    SecFilingIngestionService,
    SecFilingRetrievalService,
)
from app.agents.asset_thesis.rag.splitter import (
    SecFilingChunkSplitter,
    SplitterSettings,
)
from app.agents.asset_thesis.rag.storage import FilingCorpusStorageService
from app.agents.asset_thesis.rag.table_labels import FilingTableLabeller
from app.agents.asset_thesis.risks import ThesisRisksGraph
from app.agents.asset_thesis.runner import AssetThesisGraphRunner
from app.agents.asset_thesis.section_retrieval import SectionRetriever
from app.agents.asset_thesis.synthesis import ThesisSynthesisService
from app.agents.sec_analyst.analyst import CompanyFilingsReader, SecAnalyst
from app.agents.sec_analyst.answer import SecAnswerWriter
from app.agents.sec_analyst.figure_reader import FigureReader
from app.agents.sec_analyst.links import PassageLinker
from app.agents.sec_analyst.search import PassageReranker, SecAnalystSearch
from app.core.config import Settings, get_settings
from app.infrastructure.db.database import Database
from app.infrastructure.db.filing_metadata_repository import SqlFilingMetadataRepository
from app.infrastructure.db.source_data_repository import SourceDataRepository
from app.llm.base import BaseChatModelClient
from app.llm.ollama_client import OllamaChatClient
from app.llm.onnx_reranker import OnnxPassageReranker
from app.llm.prompts.feature_snapshot_prompt_builder import StockSnapshotPromptBuilder
from app.llm.prompts.thesis_catalysts_prompt_builder import (
    ThesisCatalystsPromptBuilder,
)
from app.llm.prompts.thesis_filing_prompt_builder import ThesisFilingPromptBuilder
from app.llm.prompts.thesis_guidance_prompt_builder import (
    ThesisGuidancePromptBuilder,
)
from app.llm.prompts.thesis_overview_prompt_builder import ThesisOverviewPromptBuilder
from app.llm.prompts.thesis_risks_prompt_builder import ThesisRisksPromptBuilder
from app.llm.prompts.thesis_synthesis_prompt_builder import (
    ThesisSynthesisPromptBuilder,
)
from app.llm.tokenization import (
    ChatTokenCounter,
    ChatTokenizerUnavailableError,
    EstimatedChatTokenCounter,
    LocalChatTokenCounter,
    NomicTokenCounter,
)
from app.market_data.fmp_provider import FmpProvider
from app.market_data.sec_edgar_provider import SecEdgarClient
from app.market_data.yfinance_expectations import YFinanceExpectationsProvider
from app.market_data.yfinance_provider import (
    YFinanceCompanyProfileProvider,
    YFinanceMarketHistoryProvider,
)
from app.services.asset_snapshot_service import AssetSnapshotService
from app.services.asset_thesis_service import AssetThesisService
from app.services.chat_service import ChatService
from app.services.snapshot_artifact_persistence_service import (
    SnapshotArtifactPersistenceService,
)
from app.services.thesis_artifact_persistence_service import (
    ThesisArtifactPersistenceService,
)

logger = logging.getLogger(__name__)


def get_ollama_client() -> OllamaChatClient:
    return OllamaChatClient()


def get_snapshot_llm_client() -> OllamaChatClient:
    settings = get_settings()
    return OllamaChatClient(
        model=settings.snapshot_model, reasoning=settings.asset_snapshot_reasoning
    )


def get_stock_prompt_builder() -> StockSnapshotPromptBuilder:
    return StockSnapshotPromptBuilder()


@cache
def get_database() -> Database:
    return Database(path=get_settings().spider_ai_db_path)


@cache
def get_snapshot_artifact_persistence_service() -> SnapshotArtifactPersistenceService:
    settings = get_settings()
    return SnapshotArtifactPersistenceService(
        database=get_database(),
        model=settings.snapshot_model,
        prompt_version="stock_snapshot_peer_landscape_v4",
    )


@cache
def get_yfinance_provider() -> YFinanceCompanyProfileProvider:
    return YFinanceCompanyProfileProvider()


@cache
def get_optional_fmp_provider() -> FmpProvider | None:
    settings = get_settings()
    if (
        not settings.fmp_enabled
        or not settings.fmp_api_key
        or not settings.fmp_api_key.strip()
    ):
        return None

    return FmpProvider()


@cache
def get_company_peers_tool() -> CompanyPeersTool:
    return CompanyPeersTool(
        provider=get_optional_fmp_provider(),
        profile_tool=get_profile_tool(),
    )


@cache
def get_company_fundamentals_tool() -> CompanyFundamentalsTool:
    return CompanyFundamentalsTool(provider=get_yfinance_provider())


@cache
def get_profile_tool() -> CompanyProfileTool:
    return CompanyProfileTool(
        primary_provider=get_yfinance_provider(),
        fallback_provider=get_optional_fmp_provider(),
    )


def get_stock_snapshot_subgraph(
    profile_tool: CompanyProfileTool = Depends(get_profile_tool),
    company_peers_tool: CompanyPeersTool = Depends(get_company_peers_tool),
    company_fundamentals_tool: CompanyFundamentalsTool = Depends(
        get_company_fundamentals_tool
    ),
    prompt_builder: StockSnapshotPromptBuilder = Depends(get_stock_prompt_builder),
    llm_client: OllamaChatClient = Depends(get_snapshot_llm_client),
) -> StockSnapshotSubgraph:
    return StockSnapshotSubgraph(
        company_profile_tool=profile_tool,
        company_peers_tool=company_peers_tool,
        company_fundamentals_tool=company_fundamentals_tool,
        prompt_builder=prompt_builder,
        llm_client=llm_client,
    )


def get_asset_snapshot_router_graph(
    stock_snapshot_subgraph: StockSnapshotSubgraph = Depends(
        get_stock_snapshot_subgraph
    ),
    persistence_service: SnapshotArtifactPersistenceService = Depends(
        get_snapshot_artifact_persistence_service
    ),
) -> AssetSnapshotRouterGraph:
    return AssetSnapshotRouterGraph(
        stock_snapshot_subgraph=stock_snapshot_subgraph,
        persistence=persistence_service,
    )


def get_graph_runner(
    router_graph: AssetSnapshotRouterGraph = Depends(get_asset_snapshot_router_graph),
) -> AssetSnapshotGraphRunner:
    return AssetSnapshotGraphRunner(router_graph=router_graph)


def get_chat_service(
    llm_client: OllamaChatClient = Depends(get_ollama_client),
) -> ChatService:
    return ChatService(
        llm_client=llm_client,
        analyst=get_sec_analyst(),
        analyst_model=get_settings().sec_analyst_answer_model,
    )


def get_asset_snapshot_service(
    graph_runner: AssetSnapshotGraphRunner = Depends(get_graph_runner),
) -> AssetSnapshotService:
    return AssetSnapshotService(graph_runner=graph_runner)


def build_asset_snapshot_service() -> AssetSnapshotService:
    """The same service without a request, for callers outside FastAPI."""
    subgraph = get_stock_snapshot_subgraph(
        profile_tool=get_profile_tool(),
        company_peers_tool=get_company_peers_tool(),
        company_fundamentals_tool=get_company_fundamentals_tool(),
        prompt_builder=get_stock_prompt_builder(),
        llm_client=get_snapshot_llm_client(),
    )
    router_graph = get_asset_snapshot_router_graph(
        stock_snapshot_subgraph=subgraph,
        persistence_service=get_snapshot_artifact_persistence_service(),
    )
    return get_asset_snapshot_service(get_graph_runner(router_graph))


@cache
def get_asset_thesis_graph() -> AssetThesisGraph:
    return AssetThesisGraph(
        data_preparation=get_thesis_data_preparation_graph(),
        asset_overview=get_thesis_overview_graph(),
        catalysts=get_thesis_catalysts_graph(),
        risks=get_thesis_risks_graph(),
        guidance=get_thesis_guidance_service(),
        synthesis=get_thesis_synthesis_service(),
        persistence=get_thesis_artifact_persistence_service(),
        freshness_policy=get_thesis_freshness_policy(),
    )


def thesis_prompt_versions() -> dict[str, str]:
    """One prompt version per Thesis LLM stage, saved with every run."""
    return {
        "overview": ThesisOverviewPromptBuilder.version,
        "guidance": ThesisGuidancePromptBuilder.version,
        "catalysts": ThesisCatalystsPromptBuilder.version,
        "risks": ThesisRisksPromptBuilder.version,
        "synthesis": ThesisSynthesisPromptBuilder.version,
    }


@cache
def get_thesis_artifact_persistence_service() -> ThesisArtifactPersistenceService:
    settings = get_settings()
    return ThesisArtifactPersistenceService(
        database=get_database(),
        model=settings.ollama_chat_model,
        prompt_versions=thesis_prompt_versions(),
        # Legacy column name (migration 005): v1 records its method version.
        valuation_policy_version=THESIS_METHOD_VERSION,
    )


@cache
def get_nomic_token_counter() -> NomicTokenCounter:
    return NomicTokenCounter(get_settings().thesis_rag_tokenizer_cache_path)


@cache
def get_filing_embeddings() -> OllamaFilingEmbeddingGenerator:
    return build_filing_embeddings(get_settings(), get_nomic_token_counter())


@cache
def get_filing_contextualizer() -> FilingChunkContextualizer | None:
    settings = get_settings()
    if not settings.thesis_rag_context_enabled:
        return None
    return FilingChunkContextualizer(
        SqlFilingMetadataRepository(get_database()),
        OllamaChatClient(
            reasoning=False,
            model=settings.thesis_rag_context_model,
            num_ctx=settings.thesis_rag_context_num_ctx,
            num_predict=settings.thesis_rag_context_num_predict,
        ),
        model=settings.thesis_rag_context_model,
        group_size=settings.thesis_rag_context_group_size,
        max_chars=settings.thesis_rag_context_max_chars,
        skip_exhibits=_skipped_exhibits(settings),
    )


def _skipped_exhibits(settings: Settings) -> list[str]:
    return [
        item.strip()
        for item in settings.thesis_rag_retrieval_skip_exhibits.split(",")
        if item.strip()
    ]


@cache
def get_filing_vector_index() -> ChromaFilingVectorIndex:
    return ChromaFilingVectorIndex(get_settings().spider_ai_chroma_path)


@cache
def get_filing_retrieval_service() -> SecFilingRetrievalService:
    """Independent RAG entry point; graph wiring follows in a later stage."""
    settings = get_settings()
    metadata = SqlFilingMetadataRepository(get_database())
    contextualizer = get_filing_contextualizer()
    return SecFilingRetrievalService(
        metadata,
        get_filing_embeddings(),
        get_filing_vector_index(),
        reranker=(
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
        ),
        candidate_k=settings.thesis_rag_retrieval_candidate_k,
        hybrid_ranker=(
            HybridFilingCandidateRanker(
                lexical_k=settings.thesis_rag_retrieval_lexical_k,
                dense_weight=settings.thesis_rag_retrieval_fusion_dense_weight,
                rrf_k=settings.thesis_rag_retrieval_fusion_rrf_k,
                facet_diversity=settings.thesis_rag_retrieval_facet_diversity_enabled,
            )
            if settings.thesis_rag_retrieval_hybrid_enabled
            else None
        ),
        skip_exhibits=_skipped_exhibits(settings),
        contexts=metadata if contextualizer else None,
        context_version=contextualizer.version if contextualizer else None,
    )


@cache
def get_thesis_filing_prompt_builder() -> ThesisFilingPromptBuilder:
    return ThesisFilingPromptBuilder()


@cache
def get_filing_chat_token_counter() -> ChatTokenCounter:
    settings = get_settings()
    if settings.ollama_chat_model != settings.thesis_rag_chat_tokenizer_model:
        logger.warning(
            "thesis_rag.chat_tokenizer.fallback model=%s reason=model_mismatch",
            settings.ollama_chat_model,
        )
        return EstimatedChatTokenCounter(settings.ollama_chat_model)
    counter = LocalChatTokenCounter(
        model=settings.ollama_chat_model,
        tokenizer_model=settings.thesis_rag_chat_tokenizer_model,
        tokenizer_id=settings.thesis_rag_chat_tokenizer_id,
        tokenizer_revision=settings.thesis_rag_chat_tokenizer_revision,
        cache_dir=settings.thesis_rag_tokenizer_cache_path,
    )
    try:
        counter.ensure_available()
    except ChatTokenizerUnavailableError as exc:
        logger.warning(
            "thesis_rag.chat_tokenizer.fallback model=%s reason=%s",
            settings.ollama_chat_model,
            exc,
        )
        return EstimatedChatTokenCounter(settings.ollama_chat_model)
    return counter


@cache
def get_filing_context_builder() -> SecFilingContextBuilder:
    return _context_builder(get_filing_chat_token_counter())


def _context_builder(counter: ChatTokenCounter) -> SecFilingContextBuilder:
    settings = get_settings()
    margin = settings.thesis_rag_generation_safety_margin_tokens
    if counter.count_kind == "estimated":
        margin = max(
            margin, settings.thesis_rag_generation_fallback_safety_margin_tokens
        )
    return SecFilingContextBuilder(
        counter,
        get_thesis_filing_prompt_builder(),
        context_window_tokens=settings.ollama_num_ctx,
        # The prompt and the longest allowed answer must fit the window together;
        # Ollama silently drops the start of the prompt otherwise.
        reserved_output_tokens=max(
            settings.thesis_rag_generation_reserved_output_tokens,
            settings.ollama_num_predict,
        ),
        safety_margin_tokens=margin,
    )


def get_filing_analytical_generator() -> SecFilingAnalyticalGenerator:
    return SecFilingAnalyticalGenerator(
        get_ollama_client(),
        get_thesis_filing_prompt_builder(),
        get_filing_chat_token_counter(),
        model_version=get_settings().ollama_chat_model,
    )


def get_filing_rag_pipeline() -> SecFilingRagPipeline:
    return SecFilingRagPipeline(
        get_filing_retrieval_service(),
        get_filing_context_builder(),
        get_filing_analytical_generator(),
    )


def get_asset_thesis_graph_runner(
    thesis_graph: AssetThesisGraph = Depends(get_asset_thesis_graph),
) -> AssetThesisGraphRunner:
    return AssetThesisGraphRunner(
        thesis_graph=thesis_graph, trace_dir=get_settings().llm_trace_dir
    )


def get_asset_thesis_service(
    graph_runner: AssetThesisGraphRunner = Depends(get_asset_thesis_graph_runner),
) -> AssetThesisService:
    return AssetThesisService(graph_runner=graph_runner)


@cache
def get_filing_ingestion_service() -> SecFilingIngestionService:
    settings = get_settings()
    return SecFilingIngestionService(
        FilingCorpusStorageService(
            FileRawFilingStore(settings.spider_ai_sec_filings_path),
            SqlFilingMetadataRepository(get_database()),
            get_filing_vector_index(),
        ),
        SecHtmlFilingParser(),
        get_filing_chunk_splitter(),
        get_filing_embeddings(),
        get_filing_contextualizer(),
    )


@cache
def get_filing_chunk_splitter() -> SecFilingChunkSplitter:
    settings = get_settings()
    return SecFilingChunkSplitter(
        SplitterSettings(
            max_tokens=settings.thesis_rag_chunk_max_tokens,
            max_chars=settings.thesis_rag_chunk_max_chars,
            overlap_tokens=settings.thesis_rag_chunk_overlap_tokens,
            embedding_max_tokens=settings.ollama_embedding_max_input_tokens,
            embedding_max_chars=settings.ollama_embedding_max_input_chars,
        ),
        get_nomic_token_counter(),
    )


@cache
def get_sec_client() -> SecEdgarClient:
    settings = get_settings()
    return SecEdgarClient(
        settings.sec_user_agent,
        requests_per_second=settings.sec_requests_per_second,
    )


@cache
def get_source_data_repository() -> SourceDataRepository:
    return SourceDataRepository(get_database())


@cache
def get_thesis_market_data_tool() -> MarketDataTool:
    settings = get_settings()
    return MarketDataTool(
        YFinanceMarketHistoryProvider(),
        get_source_data_repository(),
        history_period=settings.thesis_market_history_period,
        benchmark=settings.thesis_market_benchmark,
        quote_max_age=timedelta(minutes=settings.thesis_market_quote_max_age_minutes),
    )


@cache
def get_thesis_expectations_tool() -> ExpectationsTool:
    settings = get_settings()
    return ExpectationsTool(
        YFinanceExpectationsProvider(),
        get_source_data_repository(),
        policy=ExpectationsPolicy(
            target_window_days=settings.thesis_expectations_target_window_days,
            split_min_firms=settings.thesis_expectations_split_min_firms,
            max_option_spread=settings.thesis_expectations_max_option_spread,
            earnings_moves=settings.thesis_expectations_earnings_moves,
            revenue_base_tolerance=(
                settings.thesis_expectations_revenue_base_tolerance
            ),
        ),
        max_age=timedelta(minutes=settings.thesis_expectations_max_age_minutes),
    )


@cache
def get_thesis_company_facts_tool() -> CompanyFactsTool:
    return CompanyFactsTool(get_sec_client(), get_source_data_repository())


@cache
def get_thesis_data_preparation_graph() -> ThesisDataPreparationGraph:
    return ThesisDataPreparationGraph(
        get_sec_client(),
        SecFilingCorpusSelector(get_sec_client(), get_filing_ingestion_service()),
        get_thesis_company_facts_tool(),
        get_thesis_market_data_tool(),
        get_thesis_expectations_tool(),
    )


@cache
def get_thesis_generation_policy() -> GenerationPolicy:
    settings = get_settings()
    return GenerationPolicy(
        infra_retries=settings.thesis_llm_infra_retries,
        infra_backoff_seconds=settings.thesis_llm_infra_backoff_seconds,
    )


@cache
def get_thesis_overview_graph() -> ThesisAssetOverviewGraph:
    return ThesisAssetOverviewGraph(
        get_thesis_section_retriever(),
        get_filing_context_builder(),
        ThesisOverviewPromptBuilder(),
        OllamaChatClient(),
        policy=get_thesis_generation_policy(),
    )


@cache
def get_thesis_catalysts_graph() -> ThesisCatalystsGraph:
    return ThesisCatalystsGraph(
        get_thesis_section_retriever(),
        get_filing_context_builder(),
        ThesisCatalystsPromptBuilder(),
        OllamaChatClient(),
        policy=get_thesis_generation_policy(),
    )


@cache
def get_thesis_risks_graph() -> ThesisRisksGraph:
    return ThesisRisksGraph(
        get_thesis_section_retriever(),
        get_filing_context_builder(),
        ThesisRisksPromptBuilder(),
        OllamaChatClient(),
        policy=get_thesis_generation_policy(),
    )


@cache
def get_thesis_section_retriever() -> SectionRetriever:
    return SectionRetriever(
        get_filing_retrieval_service(),
        SqlFilingMetadataRepository(get_database()),
        top_k=get_settings().thesis_section_retrieval_top_k,
    )


@cache
def get_thesis_synthesis_service() -> ThesisSynthesisService:
    return ThesisSynthesisService(
        OllamaChatClient(),
        ThesisSynthesisPromptBuilder(),
        policy=get_thesis_generation_policy(),
        stance_policy=StancePolicy(
            min_analysts=get_settings().thesis_stance_min_analysts,
            guidance_tolerance=get_settings().thesis_stance_guidance_tolerance,
        ),
    )


@cache
def get_thesis_guidance_service() -> ThesisGuidanceService:
    return ThesisGuidanceService(
        get_thesis_section_retriever(),
        get_filing_context_builder(),
        ThesisGuidancePromptBuilder(),
        OllamaChatClient(),
        policy=get_thesis_generation_policy(),
    )


@cache
def get_thesis_freshness_policy() -> FreshnessPolicy:
    settings = get_settings()
    return FreshnessPolicy(
        lookback_days=settings.thesis_freshness_lookback_days,
        min_reaction=settings.thesis_freshness_min_reaction,
        caught_up_share=settings.thesis_freshness_caught_up_share,
        volatility_days=settings.thesis_freshness_volatility_days,
    )


def build_economic_thesis_graph(
    llm: BaseChatModelClient, copier: BaseChatModelClient
) -> EconomicThesisGraph:
    """The economic thesis with chosen model clients; not behind a route yet.

    ``copier`` only copies numbers out of results letters.
    """
    settings = get_settings()
    sec = get_sec_client()
    history = FinancialHistoryTool(sec, get_source_data_repository())
    return EconomicThesisGraph(
        sec=sec,
        corpus_selector=SecFilingCorpusSelector(sec, get_filing_ingestion_service()),
        recent_filings=RecentFilingsReader(
            sec,
            SecHtmlFilingParser(),
            get_filing_chunk_splitter(),
            letter_max_chars=settings.economic_letter_max_chars,
            max_events=settings.economic_events,
        ),
        history=history,
        market_data=get_thesis_market_data_tool(),
        peers=PeersTool(
            get_optional_fmp_provider(),
            sec,
            history,
            max_candidates=settings.economic_peer_candidates,
            max_peers=settings.economic_peers,
        ),
        retriever=get_thesis_section_retriever(),
        llm=llm,
        copier=copier,
        label_policy=LabelPolicy(
            fast_growth=settings.economic_fast_growth,
            cyclical_drop=settings.economic_cyclical_drop,
        ),
        limits=PassageLimits(
            passages=settings.economic_passages_max_chars,
            new=settings.economic_new_passages_max_chars,
            letter=settings.economic_letter_excerpt_max_chars,
        ),
        policy=get_thesis_generation_policy(),
    )


@cache
def get_economic_thesis_graph() -> EconomicThesisGraph:
    return build_economic_thesis_graph(OllamaChatClient(), _copying_client())


def _copying_client() -> OllamaChatClient:
    """Reasoning off for a thinking model; others take no reasoning option."""
    thinks = get_settings().ollama_chat_reasoning is not None
    return OllamaChatClient(reasoning=False if thinks else None)


@cache
def get_sec_passage_reranker() -> OnnxPassageReranker | None:
    settings = get_settings()
    if not settings.sec_analyst_rerank_enabled:
        return None
    return OnnxPassageReranker(
        model=settings.sec_analyst_rerank_model,
        revision=settings.sec_analyst_rerank_model_revision,
        file=settings.sec_analyst_rerank_model_file,
        cache_dir=settings.thesis_rag_tokenizer_cache_path,
        max_tokens=settings.sec_analyst_rerank_max_tokens,
        batch_size=settings.sec_analyst_rerank_batch_size,
        threads=settings.sec_analyst_rerank_threads,
    )


def build_sec_reword_client(model: str, *, can_think: bool) -> OllamaChatClient:
    """A small model with a small window: the prompt is short, the reply shorter."""
    settings = get_settings()
    return OllamaChatClient(
        # Rewording is a copying-style task: thinking only adds time.
        reasoning=False,
        can_think=can_think,
        model=model,
        num_ctx=settings.sec_analyst_reword_num_ctx,
        num_predict=settings.sec_analyst_reword_num_predict,
    )


@cache
def get_filing_table_labeller() -> FilingTableLabeller:
    settings = get_settings()
    return FilingTableLabeller(
        FileRawFilingStore(settings.spider_ai_sec_filings_path),
        SqlFilingMetadataRepository(get_database()),
        SecHtmlFilingParser(),
        max_documents=settings.sec_analyst_table_label_filings,
    )


def build_sec_analyst_search(
    llm: BaseChatModelClient, reranker: PassageReranker | None
) -> SecAnalystSearch:
    settings = get_settings()
    return SecAnalystSearch(
        get_filing_retrieval_service(),
        SqlFilingMetadataRepository(get_database()),
        llm,
        phrases=settings.sec_analyst_phrases,
        phrase_top_k=settings.sec_analyst_phrase_top_k,
        question_weight=settings.sec_analyst_question_weight,
        question_slots=settings.sec_analyst_question_slots,
        opinion_question_passages=settings.sec_analyst_opinion_question_passages,
        reranker=reranker,
        rerank_candidates=settings.sec_analyst_rerank_candidates,
        rerank_weight=settings.sec_analyst_rerank_weight,
        table_labeller=get_filing_table_labeller(),
    )


@cache
def get_sec_analyst_search() -> SecAnalystSearch:
    settings = get_settings()
    return build_sec_analyst_search(
        build_sec_reword_client(
            settings.sec_analyst_reword_model,
            can_think=settings.sec_analyst_reword_can_think,
        ),
        get_sec_passage_reranker(),
    )


@cache
def get_sec_answer_writer() -> SecAnswerWriter:
    settings = get_settings()
    model = settings.sec_analyst_answer_model
    counter = (
        get_filing_chat_token_counter()
        if model == settings.ollama_chat_model
        else EstimatedChatTokenCounter(model)
    )
    return SecAnswerWriter(
        OllamaChatClient(model=model, reasoning=settings.sec_analyst_answer_reasoning),
        _context_builder(counter),
        policy=get_thesis_generation_policy(),
        figures=(
            FigureReader(
                OllamaChatClient(
                    model=model, reasoning=settings.sec_analyst_check_figures_reasoning
                )
            )
            if settings.sec_analyst_check_figures
            else None
        ),
    )


@cache
def get_sec_analyst() -> SecAnalyst:
    settings = get_settings()
    sec = get_sec_client()
    return SecAnalyst(
        CompanyFilingsReader(
            sec,
            SecFilingCorpusSelector(sec, get_filing_ingestion_service()),
            max_age=timedelta(minutes=settings.sec_analyst_filings_max_age_minutes),
        ),
        get_sec_analyst_search(),
        get_sec_answer_writer(),
        top_k=settings.sec_analyst_top_k,
        links=PassageLinker(
            FileRawFilingStore(settings.spider_ai_sec_filings_path),
            SqlFilingMetadataRepository(get_database()),
            SecHtmlFilingParser(),
        ),
    )


def reload_models() -> None:
    """Read the settings again and rebuild what holds a snapshot or answer model."""
    get_settings.cache_clear()
    get_snapshot_artifact_persistence_service.cache_clear()
    get_sec_answer_writer.cache_clear()
    get_sec_analyst.cache_clear()
