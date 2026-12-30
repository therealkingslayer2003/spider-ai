"""Asset Snapshot services."""

from functools import cache

from fastapi import Depends

from app.composition.shared import get_database, get_optional_fmp_provider
from app.core.config import get_settings
from app.llm.ollama_client import OllamaChatClient
from app.market_data.yfinance_provider import YFinanceCompanyProfileProvider
from app.workflows.asset_snapshot.persistence import SnapshotArtifactPersistenceService
from app.workflows.asset_snapshot.prompts.builder import StockSnapshotPromptBuilder
from app.workflows.asset_snapshot.router.graph import AssetSnapshotRouterGraph
from app.workflows.asset_snapshot.runner import AssetSnapshotGraphRunner
from app.workflows.asset_snapshot.service import AssetSnapshotService
from app.workflows.asset_snapshot.stock.graph import StockSnapshotSubgraph
from app.workflows.asset_snapshot.tools import (
    CompanyFundamentalsTool,
    CompanyPeersTool,
    CompanyProfileTool,
)


def get_snapshot_llm_client() -> OllamaChatClient:
    settings = get_settings()
    return OllamaChatClient(
        model=settings.snapshot_model, reasoning=settings.asset_snapshot_reasoning
    )


def get_stock_prompt_builder() -> StockSnapshotPromptBuilder:
    return StockSnapshotPromptBuilder()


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
