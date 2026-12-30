"""Token counting for the chat model, and what it leaves for the context."""

from pathlib import Path
from typing import Any

import pytest

from app.composition import filings as filings_setup
from app.core.config import Settings
from app.llm import tokenization
from app.llm.tokenization import (
    ChatTokenizerUnavailableError,
    EstimatedChatTokenCounter,
    LocalChatTokenCounter,
)
from tests.filings.samples import QuestionPrompt, make_bundle, make_excerpt


class _ChatTokenizer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def encode(
        self, text: str, *, add_special_tokens: bool, truncation: bool
    ) -> list[int]:
        assert not add_special_tokens and not truncation
        self.calls.append(("text", text))
        return [1] * len(text.split())

    def apply_chat_template(
        self,
        messages: list[dict[str, str]],
        *,
        tokenize: bool,
        add_generation_prompt: bool,
        truncation: bool,
    ) -> list[int]:
        assert tokenize and add_generation_prompt and not truncation
        assert len(messages) == 1 and messages[0]["role"] == "user"
        self.calls.append(("prompt", messages[0]["content"]))
        return [1] * (len(messages[0]["content"].split()) + 4)


def test_local_chat_tokenizer_counts_prompt_and_pins_model(tmp_path: Path) -> None:
    tokenizer = _ChatTokenizer()
    counter = LocalChatTokenCounter(
        model="qwen3:14b",
        tokenizer_model="qwen3:14b",
        tokenizer_id="Qwen/Qwen3-14B",
        tokenizer_revision="revision-a",
        cache_dir=tmp_path,
        tokenizer=tokenizer,
    )
    assert counter.count_text("two words") == 2
    assert counter.count_prompt("two words") == 6
    assert tokenizer.calls == [("text", "two words"), ("prompt", "two words")]
    newer = LocalChatTokenCounter(
        model="qwen3:14b",
        tokenizer_model="qwen3:14b",
        tokenizer_id="Qwen/Qwen3-14B",
        tokenizer_revision="revision-b",
        cache_dir=tmp_path,
        tokenizer=tokenizer,
    )
    assert newer.version != counter.version
    with pytest.raises(ValueError, match="another Ollama model"):
        LocalChatTokenCounter(
            model="llama3.1:8b",
            tokenizer_model="qwen3:14b",
            tokenizer_id="Qwen/Qwen3-14B",
            tokenizer_revision="revision-a",
            cache_dir=tmp_path,
            tokenizer=tokenizer,
        )


@pytest.mark.parametrize("cause", ["model_mismatch", "missing_assets"])
def test_chat_counter_falls_back_with_larger_margin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cause: str
) -> None:
    monkeypatch.chdir(tmp_path)
    model = "other:8b" if cause == "model_mismatch" else "qwen3:14b"
    settings = Settings(ollama_chat_model=model)
    monkeypatch.setattr(filings_setup, "get_settings", lambda: settings)

    def unavailable(*args: Any) -> Any:
        raise ChatTokenizerUnavailableError("assets missing")

    monkeypatch.setattr(tokenization, "_load_chat_tokenizer", unavailable)
    filings_setup.get_filing_chat_token_counter.cache_clear()
    try:
        counter = filings_setup.get_filing_chat_token_counter()
        assert isinstance(counter, EstimatedChatTokenCounter)
        assert counter.count_kind == "estimated"
        assert model in counter.version
        assert counter.count_prompt("Revenue $1,234") == counter.count_text(
            "Revenue $1,234"
        )
        packed = filings_setup.build_filing_context_builder(counter).pack(
            make_bundle([make_excerpt(1, "chunk-1", "Revenue was $1,234")]),
            prompt=QuestionPrompt(),
        )
        assert packed.budget.count_kind == "estimated"
        assert packed.budget.safety_margin_tokens == 512
        assert packed.budget.counter_version == counter.version
    finally:
        filings_setup.get_filing_chat_token_counter.cache_clear()


def test_chat_counter_uses_local_assets_and_smaller_margin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings()
    monkeypatch.setattr(filings_setup, "get_settings", lambda: settings)
    monkeypatch.setattr(
        tokenization, "_load_chat_tokenizer", lambda *args: _ChatTokenizer()
    )
    filings_setup.get_filing_chat_token_counter.cache_clear()
    try:
        counter = filings_setup.get_filing_chat_token_counter()
        assert isinstance(counter, LocalChatTokenCounter)
        packed = filings_setup.build_filing_context_builder(counter).pack(
            make_bundle([make_excerpt(1, "chunk-1", "Revenue was $1,234")]),
            prompt=QuestionPrompt(),
        )
        assert packed.budget.count_kind == "local_tokenizer"
        assert packed.budget.safety_margin_tokens == 128
    finally:
        filings_setup.get_filing_chat_token_counter.cache_clear()


def test_fallback_margin_must_fit_context_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="output reserve exceeds"):
        Settings(ollama_num_ctx=2560)


def test_missing_chat_tokenizer_snapshot_is_an_offline_fallback_condition(
    tmp_path: Path,
) -> None:
    with pytest.raises(ChatTokenizerUnavailableError, match="unavailable locally"):
        tokenization._load_chat_tokenizer(
            "Qwen/Qwen3-14B", "missing-revision", str(tmp_path)
        )
