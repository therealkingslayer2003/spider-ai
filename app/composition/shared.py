"""Clients and settings every feature uses."""

from functools import cache

from app.core.config import get_settings
from app.grounding.generation import GenerationPolicy
from app.infrastructure.db.database import Database
from app.llm.ollama_client import OllamaChatClient
from app.market_data.fmp_provider import FmpProvider
from app.market_data.sec_edgar_provider import SecEdgarClient


def get_ollama_client() -> OllamaChatClient:
    return OllamaChatClient()


@cache
def get_database() -> Database:
    return Database(path=get_settings().spider_ai_db_path)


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
def get_sec_client() -> SecEdgarClient:
    settings = get_settings()
    return SecEdgarClient(
        settings.sec_user_agent,
        requests_per_second=settings.sec_requests_per_second,
    )


@cache
def get_generation_policy() -> GenerationPolicy:
    settings = get_settings()
    return GenerationPolicy(
        infra_retries=settings.thesis_llm_infra_retries,
        infra_backoff_seconds=settings.thesis_llm_infra_backoff_seconds,
    )
