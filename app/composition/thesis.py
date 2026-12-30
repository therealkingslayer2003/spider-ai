"""Thesis services: the v1 graph and the economic thesis."""

from datetime import timedelta
from functools import cache

from fastapi import Depends

from app.composition.filings import (
    context_limits,
    get_filing_chat_token_counter,
    get_filing_chunk_splitter,
    get_filing_ingestion_service,
    get_filing_retrieval_service,
)
from app.composition.shared import (
    get_database,
    get_generation_policy,
    get_ollama_client,
    get_optional_fmp_provider,
    get_sec_client,
)
from app.core.config import get_settings
from app.filings.corpus_selector import SecFilingCorpusSelector
from app.filings.html_parser import SecHtmlFilingParser
from app.infrastructure.db.filing_metadata_repository import SqlFilingMetadataRepository
from app.infrastructure.db.source_data_repository import SourceDataRepository
from app.llm.base import BaseChatModelClient
from app.llm.ollama_client import OllamaChatClient
from app.market_data.yfinance_expectations import YFinanceExpectationsProvider
from app.market_data.yfinance_provider import YFinanceMarketHistoryProvider
from app.workflows.asset_thesis.catalysts import ThesisCatalystsGraph
from app.workflows.asset_thesis.consensus import THESIS_METHOD_VERSION
from app.workflows.asset_thesis.consensus.freshness import FreshnessPolicy
from app.workflows.asset_thesis.consensus.guidance import ThesisGuidanceService
from app.workflows.asset_thesis.consensus.signals import SignalPolicy
from app.workflows.asset_thesis.consensus.stances import StancePolicy
from app.workflows.asset_thesis.data_preparation import ThesisDataPreparationGraph
from app.workflows.asset_thesis.data_preparation.expectations import ExpectationsPolicy
from app.workflows.asset_thesis.data_preparation.tools import (
    CompanyFactsTool,
    ExpectationsTool,
    MarketDataTool,
)
from app.workflows.asset_thesis.economic.chain_graph import ChainMode, ChainThesisGraph
from app.workflows.asset_thesis.economic.data import FinancialHistoryTool, PeersTool
from app.workflows.asset_thesis.economic.filings import RecentFilingsReader
from app.workflows.asset_thesis.economic.graph import EconomicThesisGraph, PassageLimits
from app.workflows.asset_thesis.economic.label import LabelPolicy
from app.workflows.asset_thesis.graph import AssetThesisGraph
from app.workflows.asset_thesis.overview import ThesisAssetOverviewGraph
from app.workflows.asset_thesis.persistence import ThesisArtifactPersistenceService
from app.workflows.asset_thesis.prompts.catalysts import ThesisCatalystsPromptBuilder
from app.workflows.asset_thesis.prompts.filing import ThesisFilingPromptBuilder
from app.workflows.asset_thesis.prompts.guidance import ThesisGuidancePromptBuilder
from app.workflows.asset_thesis.prompts.overview import ThesisOverviewPromptBuilder
from app.workflows.asset_thesis.prompts.risks import ThesisRisksPromptBuilder
from app.workflows.asset_thesis.prompts.stance import ThesisStancePromptBuilder
from app.workflows.asset_thesis.prompts.synthesis import ThesisSynthesisPromptBuilder
from app.workflows.asset_thesis.rag.analysis import SecFilingAnalyticalGenerator
from app.workflows.asset_thesis.rag.answer_context import FilingAnswerContextBuilder
from app.workflows.asset_thesis.rag.pipeline import SecFilingRagPipeline
from app.workflows.asset_thesis.risks import ThesisRisksGraph
from app.workflows.asset_thesis.runner import AssetThesisGraphRunner
from app.workflows.asset_thesis.section_retrieval import SectionRetriever
from app.workflows.asset_thesis.service import AssetThesisService
from app.workflows.asset_thesis.synthesis import ThesisSynthesisService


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
        "stance": ThesisStancePromptBuilder.version,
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
def get_thesis_filing_prompt_builder() -> ThesisFilingPromptBuilder:
    return ThesisFilingPromptBuilder()


@cache
def get_filing_context_builder() -> FilingAnswerContextBuilder:
    counter = get_filing_chat_token_counter()
    return FilingAnswerContextBuilder(
        counter, ThesisFilingPromptBuilder(), **context_limits(counter)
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
def get_thesis_overview_graph() -> ThesisAssetOverviewGraph:
    return ThesisAssetOverviewGraph(
        get_thesis_section_retriever(),
        get_filing_context_builder(),
        ThesisOverviewPromptBuilder(),
        OllamaChatClient(),
        policy=get_generation_policy(),
    )


@cache
def get_thesis_catalysts_graph() -> ThesisCatalystsGraph:
    return ThesisCatalystsGraph(
        get_thesis_section_retriever(),
        get_filing_context_builder(),
        ThesisCatalystsPromptBuilder(),
        OllamaChatClient(),
        policy=get_generation_policy(),
    )


@cache
def get_thesis_risks_graph() -> ThesisRisksGraph:
    return ThesisRisksGraph(
        get_thesis_section_retriever(),
        get_filing_context_builder(),
        ThesisRisksPromptBuilder(),
        OllamaChatClient(),
        policy=get_generation_policy(),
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
        ThesisStancePromptBuilder(),
        ThesisSynthesisPromptBuilder(),
        policy=get_generation_policy(),
        stance_policy=StancePolicy(
            min_analysts=get_settings().thesis_stance_min_analysts,
            guidance_tolerance=get_settings().thesis_stance_guidance_tolerance,
        ),
        signal_policy=SignalPolicy(
            min_revisions=get_settings().thesis_signal_min_revisions,
            revision_balance=get_settings().thesis_signal_revision_balance,
            max_growth_gap=get_settings().thesis_signal_max_growth_gap,
            growth_tolerance=get_settings().thesis_signal_growth_tolerance,
            margin_tolerance=get_settings().thesis_signal_margin_tolerance,
        ),
    )


@cache
def get_thesis_guidance_service() -> ThesisGuidanceService:
    return ThesisGuidanceService(
        get_thesis_section_retriever(),
        get_filing_context_builder(),
        ThesisGuidancePromptBuilder(),
        OllamaChatClient(),
        policy=get_generation_policy(),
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


def _economic_parts(
    llm: BaseChatModelClient, copier: BaseChatModelClient
) -> dict[str, object]:
    """What every economic thesis graph is built from."""
    settings = get_settings()
    sec = get_sec_client()
    history = FinancialHistoryTool(sec, get_source_data_repository())
    return {
        "sec": sec,
        "corpus_selector": SecFilingCorpusSelector(sec, get_filing_ingestion_service()),
        "recent_filings": RecentFilingsReader(
            sec,
            SecHtmlFilingParser(),
            get_filing_chunk_splitter(),
            letter_max_chars=settings.economic_letter_max_chars,
            max_events=settings.economic_events,
        ),
        "history": history,
        "market_data": get_thesis_market_data_tool(),
        "peers": PeersTool(
            get_optional_fmp_provider(),
            sec,
            history,
            max_candidates=settings.economic_peer_candidates,
            max_peers=settings.economic_peers,
        ),
        "retriever": get_thesis_section_retriever(),
        "llm": llm,
        "copier": copier,
        "label_policy": LabelPolicy(
            fast_growth=settings.economic_fast_growth,
            cyclical_drop=settings.economic_cyclical_drop,
        ),
        "limits": PassageLimits(
            passages=settings.economic_passages_max_chars,
            new=settings.economic_new_passages_max_chars,
            letter=settings.economic_letter_excerpt_max_chars,
        ),
        "policy": get_generation_policy(),
    }


def build_economic_thesis_graph(
    llm: BaseChatModelClient, copier: BaseChatModelClient
) -> EconomicThesisGraph:
    """The economic thesis with chosen model clients; not behind a route yet.

    ``copier`` only copies numbers out of results letters.
    """
    return EconomicThesisGraph(**_economic_parts(llm, copier))


def build_chain_thesis_graph(
    llm: BaseChatModelClient,
    copier: BaseChatModelClient,
    mode: ChainMode | None = None,
) -> ChainThesisGraph:
    """The chain thesis prototype; ``mode`` defaults to the configured one."""
    settings = get_settings()
    return ChainThesisGraph(
        mode=mode or settings.economic_chain_mode,
        topic_max_chars=settings.economic_chain_topic_max_chars,
        **_economic_parts(llm, copier),
    )


@cache
def get_economic_thesis_graph() -> EconomicThesisGraph:
    return build_economic_thesis_graph(OllamaChatClient(), _copying_client())


def _copying_client() -> OllamaChatClient:
    """Reasoning off for a thinking model; others take no reasoning option."""
    thinks = get_settings().ollama_chat_reasoning is not None
    return OllamaChatClient(reasoning=False if thinks else None)
