"""Input format of voyage-4-nano, the open-weight Voyage model, run in Ollama.

Its Ollama build ships no prompts and does not normalize Unicode, so both happen here.
https://huggingface.co/MongoDB/voyage-4-nano-GGUF
"""

import unicodedata

from app.llm.tokenization import EmbeddingTask, TokenCounter

VOYAGE_MODEL_PREFIX = "voyage-4-nano"
_PROMPTS: dict[EmbeddingTask, str] = {
    "document": "Represent the document for retrieval: ",
    "query": "Represent the query for retrieving supporting documents: ",
}

# The splitter leaves room for its own short prompt, not for these.
PROMPT_CHARS = max(len(prompt) for prompt in _PROMPTS.values())


def is_voyage_ollama_model(model: str) -> bool:
    return VOYAGE_MODEL_PREFIX in model.casefold()


def validate_voyage_ollama_model(model: str) -> None:
    if not is_voyage_ollama_model(model):
        raise ValueError("Voyage prompts require a voyage-4-nano Ollama model")


class VoyageTokenCounter:
    """Voyage prompts around the splitter's own token count.

    Passage sizes stay those of the splitter's tokenizer, so changing the embedding
    model does not re-cut the filings. Voyage's real count differs a little; Ollama
    rejects an input that is too long instead of cutting it.
    """

    def __init__(self, splitter_counter: TokenCounter) -> None:
        self._counter = splitter_counter
        self.version = f"voyage-prompts-v1;{splitter_counter.version}"

    def count_text(self, text: str) -> int:
        return self._counter.count_text(text)

    def format_embedding_input(self, text: str, task: EmbeddingTask) -> str:
        value = unicodedata.normalize("NFC", text).strip()
        if not value:
            raise ValueError("Embedding input is empty")
        return _PROMPTS[task] + value

    def count_embedding_input(self, text: str, task: EmbeddingTask) -> int:
        return self.count_text(self.format_embedding_input(text, task))
