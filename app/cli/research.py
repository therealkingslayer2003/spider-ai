"""The two features behind the chat, run in this process without the HTTP API."""

import asyncio
import logging
from importlib import import_module
from typing import Any, Protocol

import httpx
from pydantic import ValidationError

from app.agents.sec_analyst.analyst import CompanyAnswer
from app.core.config import get_settings
from app.core.exceptions import ServiceError
from app.domain.schemas.asset_snapshot import (
    AssetSnapshotRequest,
    AssetType,
    StockAssetSnapshot,
)

logger = logging.getLogger(__name__)


class Research(Protocol):
    async def start(self) -> None: ...

    async def snapshot(self, asset: str) -> StockAssetSnapshot: ...

    async def ask(self, question: str, ticker: str) -> CompanyAnswer | None:
        """None when the SEC lists no company under this ticker."""
        ...

    async def close(self) -> None: ...


class LocalResearch:
    """Builds the services from the API's composition root.

    Importing it takes seconds, so it happens in ``start``, off the event loop, while
    the chat is already on screen.
    """

    def __init__(self) -> None:
        self._dependencies: Any = None

    async def start(self) -> None:
        dependencies = await asyncio.to_thread(import_module, "app.api.dependencies")
        await dependencies.get_database().initialize()
        self._dependencies = dependencies

    async def snapshot(self, asset: str) -> StockAssetSnapshot:
        try:
            request = AssetSnapshotRequest(asset=asset, asset_type=AssetType.STOCK)
        except ValidationError as exc:
            raise ServiceError("A stock name has at most 32 characters.") from exc
        settings = get_settings()
        await _check_ollama(settings.ollama_chat_model)
        service = await asyncio.to_thread(
            self._dependencies.build_asset_snapshot_service
        )
        return await service.get_snapshot(request)

    async def ask(self, question: str, ticker: str) -> CompanyAnswer | None:
        settings = get_settings()
        if not (settings.sec_user_agent or "").strip():
            raise ServiceError(
                "The SEC needs to know who is asking. Add your contact with /setup."
            )
        models = [
            settings.ollama_chat_model,
            settings.sec_analyst_answer_model,
            settings.ollama_embedding_model,
        ]
        if settings.thesis_rag_context_enabled:
            models.append(settings.thesis_rag_context_model)
        await _check_ollama(*models)
        analyst = await asyncio.to_thread(self._dependencies.get_sec_analyst)
        return await analyst.answer(question, ticker)

    async def close(self) -> None:
        if self._dependencies is not None:
            await self._dependencies.get_database().close()


async def _check_ollama(*models: str) -> None:
    """Say what to start or install now, not after minutes of work."""
    url = get_settings().ollama_base_url
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(f"{url.rstrip('/')}/api/tags")
            response.raise_for_status()
            installed = {model["name"] for model in response.json()["models"]}
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        logger.warning("cli.ollama_unreachable", exc_info=True)
        raise ServiceError(
            f"Ollama does not answer at {url}. Start it, then try again."
        ) from exc
    missing = [
        model
        for model in dict.fromkeys(models)
        if model not in installed and f"{model}:latest" not in installed
    ]
    if missing:
        raise ServiceError(f"Ollama does not have {', '.join(missing)} installed.")
