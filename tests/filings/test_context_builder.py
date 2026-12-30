"""Packing passages into the token budget of a prompt."""

import pytest

from app.filings.context_builder import SecFilingContextBuilder, format_excerpt
from tests.filings.samples import (
    FakeChatCounter,
    QuestionPrompt,
    make_bundle,
    make_excerpt,
)


def _builder(
    *, window: int = 5000, output: int = 500, margin: int = 100
) -> SecFilingContextBuilder:
    return SecFilingContextBuilder(
        FakeChatCounter(),
        context_window_tokens=window,
        reserved_output_tokens=output,
        safety_margin_tokens=margin,
    )


def test_context_builder_deduplicates_and_packs_complete_chunks() -> None:
    first = make_excerpt(
        1, "chunk-1", "Revenue | 2026 | USD millions\nCard volume | 42"
    )
    repeated_id = first.model_copy(update={"rank": 2})
    repeated_text = make_excerpt(
        3, "chunk-3", "Revenue | 2026 | USD millions  Card volume | 42"
    )
    extra = make_excerpt(4, "chunk-4", "Other disclosed operating details")
    bundle = make_bundle([first, repeated_id, repeated_text, extra])
    prompt = QuestionPrompt()
    counter = FakeChatCounter()
    one_context = format_excerpt("E1", first)
    input_limit = counter.count_prompt(prompt.render(one_context))
    packed = _builder(window=input_limit + 100 + 20, output=100, margin=20).pack(
        bundle, prompt=QuestionPrompt()
    )
    assert packed.included_chunk_ids == ["chunk-1"]
    assert packed.excluded_chunk_ids == ["chunk-3", "chunk-4"]
    assert list(packed.citations) == ["E1"]
    assert packed.citations["E1"].chunk_id == "chunk-1"
    assert first.text in packed.formatted_context  # complete table context, no slicing
    assert packed.budget.count_kind == "local_tokenizer"
    assert packed.budget.prompt_tokens_estimated == input_limit
    assert packed.budget.deduplicated_chunks == 2
    assert packed.budget.budget_excluded_chunks == 1


def test_context_keeps_source_dates_and_section_without_technical_ids() -> None:
    item = make_excerpt(1, "chunk-1", "Net revenue | $ | 100")
    packed = _builder().pack(make_bundle([item]), prompt=QuestionPrompt())
    assert "[E1] form=10-Q" in packed.formatted_context
    assert "published=2026-07-01" in packed.formatted_context
    assert "report_period_end=2026-06-30" in packed.formatted_context
    assert "section=Note 3. Revenue" in packed.formatted_context
    assert "chunk_id=" not in packed.formatted_context
    assert "document_id=" not in packed.formatted_context
    assert "locator=" not in packed.formatted_context
    assert "https://" not in packed.formatted_context
    assert packed.citations["E1"].source.source_locator == item.source.source_locator


def test_context_builder_counts_question_instructions_and_output_reserve() -> None:
    item = make_excerpt(1, "chunk-1", "A short filing passage")
    bundle = make_bundle([item])
    counter = FakeChatCounter()
    prompt = QuestionPrompt()
    base = counter.count_prompt(prompt.render(""))
    with pytest.raises(ValueError, match="Instructions and question"):
        _builder(window=base + 100 + 20 - 1, output=100, margin=20).pack(
            bundle, prompt=QuestionPrompt()
        )
    packed = _builder(window=base + 100 + 20, output=100, margin=20).pack(
        bundle, prompt=QuestionPrompt()
    )
    assert packed.excluded_chunk_ids == ["chunk-1"]
    assert packed.budget.prompt_tokens_estimated == base
    assert packed.budget.remaining_input_tokens_estimated == 0
