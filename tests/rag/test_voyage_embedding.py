from types import SimpleNamespace
from typing import Any

import pytest

from app.agents.asset_thesis.rag.embeddings import build_filing_embeddings
from app.core.config import Settings
from app.llm.voyage_embedding import VoyageTokenCounter


class _Counter:
    version = "words"

    def count_text(self, text: str) -> int:
        return len(text.split())

    def format_embedding_input(self, text: str, task: str) -> str:
        return f"search_{task}: {text}"

    def count_embedding_input(self, text: str, task: str) -> int:
        return self.count_text(self.format_embedding_input(text, task))


class _Client:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def embed(self, **kwargs: Any) -> SimpleNamespace:
        self.calls.append(kwargs)
        return SimpleNamespace(embeddings=[[1.0, 0.0] for _ in kwargs["input"]])


def _settings(**changes: Any) -> Settings:
    return Settings(_env_file=None, **changes)  # type: ignore[call-arg]


async def test_voyage_gets_its_own_prompts_and_options() -> None:
    generator = build_filing_embeddings(
        _settings(
            ollama_embedding_model="voyage-4-nano:q8_0",
            ollama_embedding_expected_dimensions=1024,
            ollama_embedding_num_ctx=4096,
        ),
        _Counter(),  # type: ignore[arg-type]
    )
    generator._client = client = _Client()
    await generator.embed_query("Who buys on Etsy?")
    assert client.calls == [
        {
            "model": "voyage-4-nano:q8_0",
            "input": [
                "Represent the query for retrieving supporting documents: "
                "Who buys on Etsy?"
            ],
            "truncate": False,
            "dimensions": 1024,
            "options": {"num_ctx": 4096, "num_batch": 4096},
        }
    ]


async def test_nomic_requests_stay_as_they_were() -> None:
    generator = build_filing_embeddings(
        _settings(ollama_embedding_model="nomic-embed-text"),
        _Counter(),  # type: ignore[arg-type]
    )
    generator._client = client = _Client()
    await generator.embed_query("Who?")
    assert client.calls == [
        {
            "model": "nomic-embed-text",
            "input": ["search_query: Who?"],
            "truncate": False,
        }
    ]


def test_voyage_input_is_normalized_and_never_empty() -> None:
    counter = VoyageTokenCounter(_Counter())  # type: ignore[arg-type]
    assert counter.format_embedding_input("cafe\u0301", "document").endswith(
        "caf\u00e9"
    )
    with pytest.raises(ValueError, match="empty"):
        counter.format_embedding_input("  ", "query")
