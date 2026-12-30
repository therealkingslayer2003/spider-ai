from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.composition import shared as shared_setup
from app.composition import snapshot as snapshot_setup
from app.domain.schemas.asset_type import AssetType


@pytest.fixture(autouse=True)
def clear_dependency_caches() -> Iterator[None]:
    snapshot_setup.get_company_peers_tool.cache_clear()
    snapshot_setup.get_company_fundamentals_tool.cache_clear()
    snapshot_setup.get_snapshot_artifact_persistence_service.cache_clear()
    shared_setup.get_database.cache_clear()
    shared_setup.get_optional_fmp_provider.cache_clear()
    snapshot_setup.get_profile_tool.cache_clear()
    yield
    snapshot_setup.get_company_peers_tool.cache_clear()
    snapshot_setup.get_company_fundamentals_tool.cache_clear()
    snapshot_setup.get_snapshot_artifact_persistence_service.cache_clear()
    shared_setup.get_database.cache_clear()
    shared_setup.get_optional_fmp_provider.cache_clear()
    snapshot_setup.get_profile_tool.cache_clear()


def test_optional_fmp_provider_is_none_when_not_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = MagicMock(fmp_enabled=False, fmp_api_key=None)
    provider_factory = MagicMock()
    monkeypatch.setattr(shared_setup, "get_settings", lambda: settings)
    monkeypatch.setattr(shared_setup, "FmpProvider", provider_factory)

    result = shared_setup.get_optional_fmp_provider()

    assert result is None
    provider_factory.assert_not_called()


def test_optional_fmp_provider_is_available_when_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = MagicMock()
    settings = MagicMock(
        fmp_enabled=True,
        fmp_api_key="configured-key",
    )
    monkeypatch.setattr(shared_setup, "get_settings", lambda: settings)
    monkeypatch.setattr(
        shared_setup,
        "FmpProvider",
        MagicMock(return_value=provider),
    )

    result = shared_setup.get_optional_fmp_provider()

    assert result is provider


def test_database_uses_configured_local_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    path = tmp_path / "configured" / "spider-ai.db"
    settings = MagicMock(spider_ai_db_path=path)
    monkeypatch.setattr(shared_setup, "get_settings", lambda: settings)

    database = shared_setup.get_database()

    assert database.path == path.resolve()
    assert path.parent.exists()


@pytest.mark.asyncio
async def test_profile_tool_receives_composed_provider_dependencies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary = AsyncMock()
    fallback = AsyncMock()
    primary.get_company_profile.return_value = None
    fallback.get_company_profile.return_value = None
    monkeypatch.setattr(snapshot_setup, "get_yfinance_provider", lambda: primary)
    monkeypatch.setattr(snapshot_setup, "get_optional_fmp_provider", lambda: fallback)

    tool = snapshot_setup.get_profile_tool()
    result = await tool.run(asset="AAPL", asset_type=AssetType.STOCK)

    assert result is None
    primary.get_company_profile.assert_awaited_once()
    fallback.get_company_profile.assert_awaited_once()


@pytest.mark.parametrize(
    "factory_name",
    ["get_profile_tool", "get_company_peers_tool", "get_company_fundamentals_tool"],
)
def test_tool_factories_reuse_instances_across_requests(factory_name, monkeypatch):
    monkeypatch.setattr(snapshot_setup, "get_yfinance_provider", lambda: AsyncMock())
    monkeypatch.setattr(snapshot_setup, "get_optional_fmp_provider", lambda: None)
    factory = getattr(snapshot_setup, factory_name)

    assert factory() is factory()
