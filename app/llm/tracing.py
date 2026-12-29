"""Plain-text traces of LLM calls, one file per research run.

A run opens a trace with ``llm_trace(path)``; each stage labels its calls with
``llm_stage(name)``. The model client then appends every call to that file:
the stage, timing, the model's reasoning (when the model returns it), the
output, and the full prompt. Both are context variables, so parallel branches
of one graph run write to the same file without passing it through every call,
and calls outside a trace write nothing.

Each call is written with one append, so records of parallel stages never
interleave. Writes run in a worker thread to keep the event loop free.
"""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path

_trace_path: ContextVar[Path | None] = ContextVar("llm_trace_path", default=None)
_stage: ContextVar[str | None] = ContextVar("llm_trace_stage", default=None)

_RULE = "=" * 80


@contextmanager
def llm_trace(path: Path | None) -> Iterator[None]:
    """Send LLM calls made inside this block to ``path`` (``None``: no trace)."""
    token = _trace_path.set(path)
    try:
        yield
    finally:
        _trace_path.reset(token)


@contextmanager
def llm_stage(stage: str) -> Iterator[None]:
    """Label LLM calls made inside this block with a workflow stage."""
    token = _stage.set(stage)
    try:
        yield
    finally:
        _stage.reset(token)


def tracing_active() -> bool:
    return _trace_path.get() is not None


async def record_llm_call(
    *,
    model: str,
    prompt: str,
    seconds: float,
    reasoning: str | None,
    output: str | None,
    error: str | None = None,
) -> None:
    path = _trace_path.get()
    if path is None:
        return
    header = (
        f"{_RULE}\n"
        f"stage: {_stage.get() or '(unlabelled)'}\n"
        f"model: {model}\n"
        f"finished_at: {datetime.now(UTC).isoformat(timespec='seconds')}\n"
        f"seconds: {seconds:.1f}\n"
        f"prompt_chars: {len(prompt)}\n"
    )
    if error:
        header += f"error: {error}\n"
    record = (
        f"{header}"
        f"\n--- reasoning ---\n{reasoning or '(the model returned no reasoning)'}\n"
        f"\n--- output ---\n{output if output is not None else '(none)'}\n"
        f"\n--- prompt ---\n{prompt}\n\n"
    )
    await asyncio.to_thread(_append, path, record)


def _append(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(text)
