"""Thesis section generation: one retry for the schema, one for unknown citations."""

import logging

from pydantic import BaseModel

from app.core.exceptions import ServiceError
from app.grounding.generation import (
    SCHEMA_ERRORS,
    GenerationPolicy,
    SectionGeneration,
    generate_once,
)
from app.llm.base import BaseChatModelClient
from app.workflows.asset_thesis.evidence import PromptEvidence

logger = logging.getLogger(__name__)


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
        draft = await generate_once(llm, prompt, schema, policy, stage)
    except SCHEMA_ERRORS as exc:
        notes.append(f"{stage}: retried after schema failure")
        logger.warning("thesis.generate.schema_retry stage=%s error=%s", stage, exc)
        retry_prompt = (
            f"{prompt}\n\nYour previous response failed validation:\n{exc}\n"
            "Return a response that satisfies the schema."
        )
        try:
            draft = await generate_once(llm, retry_prompt, schema, policy, stage)
        except SCHEMA_ERRORS as retry_exc:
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
            draft = await generate_once(llm, retry_prompt, schema, policy, stage)
        except SCHEMA_ERRORS:
            # Keep the first valid draft; resolve() removes its unknown labels.
            notes.append(f"{stage}: citation retry failed validation; kept first")
    return SectionGeneration(draft=draft, notes=notes)
