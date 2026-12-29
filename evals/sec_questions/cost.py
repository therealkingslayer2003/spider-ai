"""What a piece of an eval run cost: seconds, and tokens by model."""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from time import perf_counter

from langchain_core.callbacks import get_usage_metadata_callback
from pydantic import BaseModel


class Tokens(BaseModel):
    input: int = 0
    output: int = 0


class Cost(BaseModel):
    seconds: float = 0
    # Chat models only: embeddings and the reranker run locally and report none.
    tokens: dict[str, Tokens] = {}


@contextmanager
def measured() -> Iterator[Cost]:
    """Filled when the block ends, failed and repeated calls included."""
    cost, started = Cost(), perf_counter()
    with get_usage_metadata_callback() as usage:
        try:
            yield cost
        finally:
            cost.seconds = round(perf_counter() - started, 1)
            cost.tokens = {
                model: Tokens(input=used["input_tokens"], output=used["output_tokens"])
                for model, used in usage.usage_metadata.items()
            }


def total(costs: Iterable[Cost]) -> Cost:
    found = Cost()
    for cost in costs:
        found.seconds += cost.seconds
        for model, used in cost.tokens.items():
            so_far = found.tokens.setdefault(model, Tokens())
            so_far.input += used.input
            so_far.output += used.output
    found.seconds = round(found.seconds, 1)
    return found
