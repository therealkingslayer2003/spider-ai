"""The two features behind the chat, run in this process without the HTTP API."""

import asyncio
import logging
import os
from importlib import import_module
from pathlib import Path
from typing import Any, Protocol

import httpx
from pydantic import ValidationError

from app.cli.models import Feature, LocalModel
from app.cli.setup import save_env
from app.core.config import get_settings
from app.core.exceptions import ServiceError
from app.domain.schemas.asset_type import AssetType
from app.workflows.asset_snapshot.schemas import (
    AssetSnapshotRequest,
    StockAssetSnapshot,
)
from app.workflows.sec_analyst.analyst import CompanyAnswer

logger = logging.getLogger(__name__)


class Research(Protocol):
    async def start(self) -> None: ...

    async def snapshot(self, asset: str) -> StockAssetSnapshot: ...

    async def ask(self, question: str, ticker: str) -> CompanyAnswer | None:
        """None when the SEC lists no company under this ticker."""
        ...

    async def models(self) -> list[LocalModel]:
        """The chat models that run on this computer."""
        ...

    async def use_model(self, feature: Feature, model: LocalModel) -> None:
        """From the next request on, and saved for later starts."""
        ...

    async def close(self) -> None: ...


class LocalResearch:
    """Builds the services from the composition root.

    Importing it takes seconds, so it happens in ``start``, off the event loop, while
    the chat is already on screen.
    """

    def __init__(self, env_file: Path) -> None:
        self._env_file = env_file
        self._dependencies: Any = None

    async def start(self) -> None:
        dependencies = await asyncio.to_thread(
            import_module, "app.composition.terminal"
        )
        await dependencies.get_database().initialize()
        self._dependencies = dependencies

    async def snapshot(self, asset: str) -> StockAssetSnapshot:
        try:
            request = AssetSnapshotRequest(asset=asset, asset_type=AssetType.STOCK)
        except ValidationError as exc:
            raise ServiceError("A stock name has at most 32 characters.") from exc
        settings = get_settings()
        await _check_ollama(settings.snapshot_model)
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
            settings.sec_analyst_reword_model,
            settings.sec_analyst_answer_model,
            settings.ollama_embedding_model,
        ]
        if settings.thesis_rag_context_enabled:
            models.append(settings.thesis_rag_context_model)
        await _check_ollama(*models)
        analyst = await asyncio.to_thread(self._dependencies.get_sec_analyst)
        return await analyst.answer(question, ticker)

    async def models(self) -> list[LocalModel]:
        found = [
            LocalModel(
                name=model["name"],
                size_gb=model.get("size", 0) / 1e9,
                thinks="thinking" in model.get("capabilities", []),
            )
            for model in await _ollama_models()
            # Cloud models are listed too, but would send the research elsewhere.
            if not model.get("remote_host")
            and "completion" in model.get("capabilities", ["completion"])
        ]
        return sorted(found, key=lambda model: model.name)

    async def use_model(self, feature: Feature, model: LocalModel) -> None:
        # Ollama refuses to let a model think that cannot; empty follows the default.
        reasoning = "" if model.thinks else "false"
        if feature == "snapshot":
            values = {
                "ASSET_SNAPSHOT_MODEL": model.name,
                "ASSET_SNAPSHOT_REASONING": reasoning,
            }
        else:
            values = {
                "SEC_ANALYST_ANSWER_MODEL": model.name,
                "SEC_ANALYST_ANSWER_REASONING": reasoning,
                # Only gpt-oss has levels; Ollama refuses them for any other model,
                # and the second reading of figures would silently not happen.
                "SEC_ANALYST_CHECK_FIGURES_REASONING": (
                    "low" if model.name.startswith("gpt-oss") else "false"
                ),
            }
        await asyncio.to_thread(save_env, self._env_file, values)
        # The environment holds the values of the start and wins over the file.
        os.environ.update(values)
        self._dependencies.reload_models()

    async def close(self) -> None:
        if self._dependencies is not None:
            await self._dependencies.get_database().close()


async def _ollama_models() -> list[dict[str, Any]]:
    url = get_settings().ollama_base_url
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(f"{url.rstrip('/')}/api/tags")
            response.raise_for_status()
            return list(response.json()["models"])
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        logger.warning("cli.ollama_unreachable", exc_info=True)
        raise ServiceError(
            f"Ollama does not answer at {url}. Start it, then try again."
        ) from exc


async def _check_ollama(*models: str) -> None:
    """Say what to start or install now, not after minutes of work."""
    installed = {model["name"] for model in await _ollama_models()}
    missing = [
        model
        for model in dict.fromkeys(models)
        if model not in installed and f"{model}:latest" not in installed
    ]
    if missing:
        raise ServiceError(f"Ollama does not have {', '.join(missing)} installed.")
