"""Local cross-encoder: reads a question and a passage together and scores the match.

Search compares a question with passages through separately made vectors and shared
words. A cross-encoder reads both at once, which is more accurate but too slow for a
whole filing, so it only orders the passages that search has already found.
"""

import asyncio
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from threading import Lock
from typing import Any

_LOAD_LOCK = Lock()


class RerankerUnavailableError(RuntimeError):
    """The configured reranker is not installed locally."""


@cache
def _load(model: str, revision: str, file: str, cache_dir: str, threads: int) -> Any:
    import onnxruntime
    from huggingface_hub import try_to_load_from_cache
    from tokenizers import Tokenizer

    paths = [
        try_to_load_from_cache(model, name, cache_dir=cache_dir, revision=revision)
        for name in (file, "tokenizer.json")
    ]
    if not all(isinstance(path, str) for path in paths):
        raise RerankerUnavailableError(
            f"Reranker {model} is not cached; see docs/thesis_rag_skeleton.md"
        )
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    session = onnxruntime.InferenceSession(
        paths[0], options, providers=["CPUExecutionProvider"]
    )
    return session, Tokenizer.from_file(paths[1])


class OnnxPassageReranker:
    def __init__(
        self,
        *,
        model: str,
        revision: str,
        file: str,
        cache_dir: Path,
        max_tokens: int,
        batch_size: int,
        threads: int,
    ) -> None:
        self.version = f"{model}@{revision[:8]}/{Path(file).stem}-t{max_tokens}"
        self._source = (model, revision, file, str(cache_dir.expanduser().resolve()))
        self._max_tokens = max_tokens
        self._batch_size = batch_size
        self._threads = threads

    async def score(self, question: str, passages: Sequence[str]) -> list[float]:
        """Higher is a better match; scores compare only within one question."""
        return await asyncio.to_thread(self._score, question, passages)

    def _score(self, question: str, passages: Sequence[str]) -> list[float]:
        import numpy as np

        # One load and one run at a time: a run already uses every allowed thread.
        with _LOAD_LOCK:
            session, tokenizer = _load(*self._source, self._threads)
            names = [item.name for item in session.get_inputs()]
            encoded = []
            for passage in passages:
                pair = tokenizer.encode(question, passage)
                pair.truncate(self._max_tokens)
                encoded.append(pair)
            scores = [0.0] * len(passages)
            # Similar lengths together, so short passages carry little padding.
            order = sorted(range(len(encoded)), key=lambda i: len(encoded[i].ids))
            for start in range(0, len(order), self._batch_size):
                batch = order[start : start + self._batch_size]
                width = max(len(encoded[i].ids) for i in batch)
                columns = {
                    "input_ids": [_pad(encoded[i].ids, width) for i in batch],
                    # The mask hides the padding, whatever ID it has.
                    "attention_mask": [
                        _pad(encoded[i].attention_mask, width) for i in batch
                    ],
                    "token_type_ids": [_pad(encoded[i].type_ids, width) for i in batch],
                }
                inputs = {name: np.array(columns[name], np.int64) for name in names}
                logits = session.run(None, inputs)[0]
                for index, value in zip(batch, logits[:, 0], strict=True):
                    scores[index] = float(value)
            return scores


def _pad(values: Sequence[int], width: int) -> list[int]:
    return [*values, *([0] * (width - len(values)))]
