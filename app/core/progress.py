"""Say what a long run is doing, for an interface that shows progress.

An interface opens ``progress_listener(callback)`` around a run, and each step calls
``report_step``. The listener is a context variable, like the LLM trace, so steps in
graph nodes and parallel tasks reach it without passing it through every call.
Without a listener, as in an API request, a report does nothing.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_listener: ContextVar[Callable[[str], None] | None] = ContextVar(
    "progress_listener", default=None
)


@contextmanager
def progress_listener(callback: Callable[[str], None]) -> Iterator[None]:
    """Send every step reported inside this block to ``callback``."""
    token = _listener.set(callback)
    try:
        yield
    finally:
        _listener.reset(token)


def report_step(text: str) -> None:
    """Name the step that starts now, in words a user understands."""
    if (listener := _listener.get()) is not None:
        listener(text)
