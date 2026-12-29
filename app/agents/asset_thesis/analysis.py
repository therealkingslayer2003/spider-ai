"""Draft pieces and code checks shared by the T3 catalyst and T4 risk subgraphs."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from app.agents.asset_thesis.baseline import build_baseline_block
from app.agents.asset_thesis.evidence import PromptEvidence
from app.agents.asset_thesis.numeric_check import (
    allowed_percentages,
    unsupported_percentages,
)
from app.agents.asset_thesis.overview.facts import build_facts_block
from app.agents.asset_thesis.rag.context_builder import SecFilingContextBuilder
from app.agents.asset_thesis.section_retrieval import SectionRetriever
from app.agents.asset_thesis.state import PreparedThesisData
from app.core.exceptions import ServiceError
from app.domain.schemas.asset_thesis import (
    BusinessLineExposure,
    CompanyFactEvidence,
    ConsensusFigure,
    GuidanceItem,
    Text,
    ThesisAssetOverview,
    ThesisExposure,
)
from app.domain.schemas.thesis_rag import FilingEvidenceBundle, FilingPackedContext
from app.llm.prompts.thesis_analysis_prompt import AnalysisPrompt


class ExposureDraft(BaseModel):
    """What the model writes about scale; code checks the line and evidence."""

    affected_business_line: Text | None = Field(
        description=(
            "A business line copied exactly from the exposure map; null when none "
            "fits or the mapping is unclear."
        )
    )
    materiality: Literal["material", "immaterial", "undetermined"] = Field(
        description=(
            "Judged against the consensus figures, not only current revenue; "
            "undetermined when the filings do not establish the scale."
        )
    )
    basis: Text = Field(
        description=(
            "The event's disclosed amount against a comparable denominator, or "
            "the charges, impairments or commitments it caused, or why the scale "
            "cannot be established."
        )
    )
    undisclosed: list[Text] = Field(
        max_length=4, description="Amounts or mappings the filings do not disclose."
    )
    evidence_ids: list[Text] = Field(
        description="Labels of the excerpts or facts that establish the scale."
    )


def finalize_exposure(
    draft: ExposureDraft, exposure_map: list[BusinessLineExposure]
) -> tuple[ThesisExposure, list[str]]:
    """Check a label-resolved exposure draft against the exposure map.

    An unknown business line becomes null (unresolved mapping). A matched line
    adds its own evidence, which supports the denominator. A materiality
    judgment needs evidence the model cited for the event itself; without it
    the judgment becomes ``undetermined``, because missing disclosure is not
    zero exposure.
    """
    notes: list[str] = []
    line = None
    if draft.affected_business_line is not None:
        wanted = draft.affected_business_line.casefold()
        line = next(
            (item for item in exposure_map if item.business_line.casefold() == wanted),
            None,
        )
        if line is None:
            notes.append(
                f"business line '{draft.affected_business_line}' is not in the "
                "exposure map; mapping left unresolved"
            )
    materiality = draft.materiality
    if materiality != "undetermined" and not draft.evidence_ids:
        notes.append(f"{materiality} judgment had no cited evidence; undetermined")
        materiality = "undetermined"
    evidence = list(draft.evidence_ids)
    if line is not None:
        evidence.extend(e for e in line.evidence_ids if e not in evidence)
    return (
        ThesisExposure(
            affected_business_line=line.business_line if line else None,
            materiality=materiality,
            basis=draft.basis,
            undisclosed=draft.undisclosed,
            evidence_ids=evidence,
        ),
        notes,
    )


def unsupported_in(texts: Iterable[str | None], allowed: set[float]) -> list[float]:
    """Percentages stated anywhere in the texts that no source supports."""
    found: list[float] = []
    for text in texts:
        if text:
            found.extend(unsupported_percentages(text, allowed))
    return found


def build_registry(
    packed: FilingPackedContext | None,
    facts: list[CompanyFactEvidence],
    *,
    retrieved_at,
    stage: str,
) -> PromptEvidence:
    """E labels from the packer, then F labels in facts-block order."""
    registry = (
        PromptEvidence.from_packed_context(packed, retrieved_at=retrieved_at)
        if packed
        else PromptEvidence()
    )
    labels = registry.add_company_facts(facts)
    expected = {fact.evidence_id: f"F{i}" for i, fact in enumerate(facts, 1)}
    if labels != expected:
        raise ServiceError(f"Thesis {stage} fact labels differ from the prompt.")
    return registry


@dataclass(frozen=True)
class SectionContext:
    """Everything a T3/T4 prompt needs, built the same way for both."""

    facts: list[CompanyFactEvidence]
    prompt: AnalysisPrompt
    bundle: FilingEvidenceBundle | None
    packed: FilingPackedContext | None
    computed_percentages: list[float]
    allowed_percentages: list[float]


class AnalysisPromptBuilder(Protocol):
    questions: tuple[str, ...]

    def prompt(
        self,
        *,
        asset: str,
        company_name: str,
        as_of: datetime,
        baseline_block: str,
        facts_block: str,
    ) -> AnalysisPrompt: ...


async def build_section_context(
    *,
    retriever: SectionRetriever,
    packer: SecFilingContextBuilder,
    prompts: AnalysisPromptBuilder,
    asset: str,
    research_id: str,
    as_of: datetime,
    prepared: PreparedThesisData,
    overview: ThesisAssetOverview,
    consensus: list[ConsensusFigure],
    guidance: list[GuidanceItem],
) -> SectionContext:
    facts = build_facts_block(prepared.financials)
    expectations = prepared.expectations
    market = prepared.market_data
    baseline = build_baseline_block(
        overview,
        consensus,
        guidance,
        targets=expectations.targets if expectations else None,
        price=market.quote.price if market and market.quote else None,
    )
    prompt = prompts.prompt(
        asset=asset,
        company_name=prepared.entity.name if prepared.entity else asset,
        as_of=as_of,
        baseline_block=baseline.text,
        facts_block=facts.text,
    )
    corpus = prepared.filings_index
    bundle = (
        await retriever.retrieve(
            questions=prompts.questions,
            asset=asset,
            research_id=research_id,
            as_of=as_of,
            corpus=corpus,
        )
        if corpus is not None
        else None
    )
    computed = facts.computed_percentages | baseline.computed_percentages
    return pack_section(
        packer, prompt, bundle, facts=facts.facts, computed_percentages=computed
    )


def pack_section(
    packer: SecFilingContextBuilder,
    prompt: AnalysisPrompt,
    bundle: FilingEvidenceBundle | None,
    *,
    facts: list[CompanyFactEvidence],
    computed_percentages: Iterable[float],
) -> SectionContext:
    packed = packer.pack(bundle, prompt=prompt) if bundle else None
    computed = sorted(set(computed_percentages))
    allowed = allowed_percentages(
        computed,
        [excerpt.text for excerpt in packed.citations.values()] if packed else [],
    )
    return SectionContext(
        facts=facts,
        prompt=prompt,
        bundle=bundle,
        packed=packed,
        computed_percentages=computed,
        allowed_percentages=sorted(allowed),
    )
