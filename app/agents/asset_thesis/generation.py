"""Bounded, schema-enforced generation for Thesis sections.

Every call goes through ``BaseChatModelClient.generate(..., response_schema=...)``.
A retry is allowed only when it adds information: the validation error, or the
list of evidence labels the model may cite. Infrastructure failures get a few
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

from app.agents.asset_thesis.evidence import PromptEvidence
from app.core.exceptions import ServiceError
from app.llm.base import BaseChatModelClient
from app.llm.tracing import llm_stage

logger = logging.getLogger(__name__)

_INFRA_ERRORS = (httpx.TransportError, ConnectionError, TimeoutError)
_SCHEMA_ERRORS = (ValidationError, OutputParserException)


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


async def generate_section[T: BaseModel](
    llm: BaseChatModelClient,
    prompt: str,
    schema: type[T],
    evidence: PromptEvidence,
    *,
    stage: str,
    policy: GenerationPolicy,
) -> SectionGeneration[T]:
    """Generate one validated draft; at most one informative retry."""
    notes: list[str] = []
    try:
        draft = await _generate(llm, prompt, schema, policy, stage)
    except _SCHEMA_ERRORS as exc:
        notes.append(f"{stage}: retried after schema failure")
        logger.warning("thesis.generate.schema_retry stage=%s error=%s", stage, exc)
        retry_prompt = (
            f"{prompt}\n\nYour previous response failed validation:\n{exc}\n"
            "Return a response that satisfies the schema."
        )
        try:
            draft = await _generate(llm, retry_prompt, schema, policy, stage)
        except _SCHEMA_ERRORS as retry_exc:
            raise ServiceError(
                f"The {stage} step returned invalid structured output."
            ) from retry_exc

    unknown = evidence.unknown_labels(draft)
    if unknown:
        notes.append(
            f"{stage}: retried after citing unsupplied labels "
            + ", ".join(sorted(unknown))
        )
        logger.warning(
            "thesis.generate.citation_retry stage=%s unknown=%s",
            stage,
            sorted(unknown),
        )
        retry_prompt = (
            f"{prompt}\n\nYour previous response cited evidence labels that were "
            f"not supplied: {', '.join(sorted(unknown))}. Cite only these labels: "
            f"{', '.join(evidence.labels) or '(none)'}. Leave evidence_ids empty "
            "for analysis that no supplied evidence supports."
        )
        try:
            draft = await _generate(llm, retry_prompt, schema, policy, stage)
        except _SCHEMA_ERRORS:
            # Keep the first valid draft; resolve() removes its unknown labels.
            notes.append(f"{stage}: citation retry failed validation; kept first")
    return SectionGeneration(draft=draft, notes=notes)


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
) -> SectionGeneration[T]:
    """Generate a draft; when code finds problems, retry once with the list.

    A second draft without problems is returned. Otherwise the draft worth more after
    the caller's repairs is, or, without ``worth``, the one with fewer problems.
    ``problems`` may be async, for a check that asks a model itself.
    """
    notes: list[str] = []
    try:
        draft = await _generate(llm, prompt, schema, policy, stage)
        found = await _found(problems, draft)
    except _SCHEMA_ERRORS as exc:
        logger.warning("thesis.generate.schema_retry stage=%s error=%s", stage, exc)
        draft, found = None, [f"The answer did not match the fields: {exc}"]
    if not found and draft is not None:
        return SectionGeneration(draft=draft)
    notes.append(f"{stage}: retried ({'; '.join(found)})")
    try:
        second = await _generate(
            llm, retry_prompt(prompt, found), schema, policy, stage
        )
    except _SCHEMA_ERRORS as exc:
        if draft is None:
            raise ServiceError(
                f"The {stage} step returned invalid structured output."
            ) from exc
        notes.append(f"{stage}: retry failed validation; kept the first answer")
        return SectionGeneration(draft=draft, notes=notes)
    left = await _found(problems, second)
    if draft is None or not left:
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


async def _generate[T: BaseModel](
    llm: BaseChatModelClient,
    prompt: str,
    schema: type[T],
    policy: GenerationPolicy,
    stage: str,
) -> T:
    for attempt in range(policy.infra_retries + 1):
        try:
            with llm_stage(stage):
                return await llm.generate(prompt, response_schema=schema)
        except _INFRA_ERRORS as exc:
            if attempt == policy.infra_retries:
                raise ServiceError(f"The {stage} step model call failed.") from exc
            delay = policy.infra_backoff_seconds * 2**attempt
            logger.warning(
                "thesis.generate.infra_retry stage=%s attempt=%d delay=%.1f",
                stage,
                attempt + 1,
                delay,
            )
            await asyncio.sleep(delay)
    raise AssertionError("unreachable")
