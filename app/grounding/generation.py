"""Bounded, schema-enforced generation shared by the workflows.

Every call goes through ``BaseChatModelClient.generate(..., response_schema=...)``.
A retry is allowed only when it adds information: the validation error, or the
problems that code found in the first answer. Infrastructure failures get a few
backoff retries. There are no other loops.
"""

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import httpx
from langchain_core.exceptions import OutputParserException
from pydantic import BaseModel, ValidationError

from app.core.exceptions import ServiceError
from app.llm.base import BaseChatModelClient
from app.llm.tracing import llm_stage

logger = logging.getLogger(__name__)

_INFRA_ERRORS = (httpx.TransportError, ConnectionError, TimeoutError)
SCHEMA_ERRORS = (ValidationError, OutputParserException)


@dataclass(frozen=True)
class GenerationPolicy:
    infra_retries: int
    infra_backoff_seconds: float

    def __post_init__(self) -> None:
        if self.infra_retries < 0 or self.infra_backoff_seconds < 0:
            raise ValueError("Generation retry settings must not be negative.")


@dataclass
class SectionGeneration[T: BaseModel]:
    draft: T
    notes: list[str] = field(default_factory=list)


async def generate_checked[T: BaseModel](
    llm: BaseChatModelClient,
    prompt: str,
    schema: type[T],
    problems: Callable[[T], list[str] | Awaitable[list[str]]],
    retry_prompt: Callable[[str, list[str]], str],
    *,
    stage: str,
    policy: GenerationPolicy,
    worth: Callable[[T], tuple[int, ...]] | None = None,
    system: str | None = None,
    usable: Callable[[T], int] | None = None,
) -> SectionGeneration[T]:
    """Generate a draft; when code finds problems, retry once with the list.

    A second draft without problems is returned. Otherwise the draft worth more after
    the caller's repairs is, or, without ``worth``, the one with fewer problems.
    When the caller drops bad items instead, ``usable`` counts the good ones and the
    draft with more of them is returned, even over one without problems: counting
    problems would reward writing less.
    ``problems`` may be async, for a check that asks a model itself.
    """
    notes: list[str] = []
    try:
        draft = await generate_once(llm, prompt, schema, policy, stage, system)
        found = await _found(problems, draft)
    except SCHEMA_ERRORS as exc:
        logger.warning("generation.schema_retry stage=%s error=%s", stage, exc)
        draft, found = None, [f"The answer did not match the fields: {exc}"]
    if not found and draft is not None:
        return SectionGeneration(draft=draft)
    notes.append(f"{stage}: retried ({'; '.join(found)})")
    try:
        second = await generate_once(
            llm, retry_prompt(prompt, found), schema, policy, stage, system
        )
    except SCHEMA_ERRORS as exc:
        if draft is None:
            raise ServiceError(
                f"The {stage} step returned invalid structured output."
            ) from exc
        notes.append(f"{stage}: retry failed validation; kept the first answer")
        return SectionGeneration(draft=draft, notes=notes)
    left = await _found(problems, second)
    if draft is None:
        draft = second
    elif usable is not None:
        draft = second if usable(second) >= usable(draft) else draft
    elif not left:
        draft = second
    elif worth is not None:
        draft = second if worth(second) >= worth(draft) else draft
    elif len(left) <= len(found):
        draft = second
    return SectionGeneration(draft=draft, notes=notes)


async def _found[T: BaseModel](
    problems: Callable[[T], list[str] | Awaitable[list[str]]], draft: T
) -> list[str]:
    found = problems(draft)
    return await found if inspect.isawaitable(found) else found


async def generate_once[T: BaseModel](
    llm: BaseChatModelClient,
    prompt: str,
    schema: type[T],
    policy: GenerationPolicy,
    stage: str,
    system: str | None = None,
) -> T:
    # Only clients that take standing instructions are sent them.
    extra = {"system": system} if system else {}
    for attempt in range(policy.infra_retries + 1):
        try:
            with llm_stage(stage):
                return await llm.generate(prompt, response_schema=schema, **extra)
        except _INFRA_ERRORS as exc:
            if attempt == policy.infra_retries:
                raise ServiceError(f"The {stage} step model call failed.") from exc
            delay = policy.infra_backoff_seconds * 2**attempt
            logger.warning(
                "generation.infra_retry stage=%s attempt=%d delay=%.1f",
                stage,
                attempt + 1,
                delay,
            )
            await asyncio.sleep(delay)
    raise AssertionError("unreachable")
