"""Shared Thesis plumbing: evidence labels, bounded generation, prompt packing."""

from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

import httpx
import pytest
from pydantic import BaseModel

from app.core.exceptions import ServiceError
from app.domain.schemas.asset_thesis import CompanyFactEvidence, ThesisClaim
from app.filings.schemas import (
    FilingCorpusVersion,
    FilingDocumentVersion,
    FilingEvidenceBundle,
    FilingEvidenceExcerpt,
    FilingEvidenceSource,
    FilingRetrievalRequest,
)
from app.grounding.generation import GenerationPolicy
from app.workflows.asset_thesis.evidence import PromptEvidence, filing_evidence_id
from app.workflows.asset_thesis.generation import generate_section
from app.workflows.asset_thesis.prompts.filing import ThesisFilingPromptBuilder
from app.workflows.asset_thesis.rag.answer_context import FilingAnswerContextBuilder

AS_OF = datetime(2026, 7, 2, tzinfo=UTC)
POLICY = GenerationPolicy(infra_retries=2, infra_backoff_seconds=0)


def _request() -> FilingRetrievalRequest:
    return FilingRetrievalRequest(
        research_id="research-1",
        question="What drives revenue?",
        asset="TEST",
        issuer_cik="0000000123",
        as_of=AS_OF,
        corpus=FilingCorpusVersion(corpus_id="corpus-1", index_version="index-1"),
        top_k=3,
    )


def _excerpt(rank: int, text: str) -> FilingEvidenceExcerpt:
    return FilingEvidenceExcerpt(
        rank=rank,
        chunk_id=f"chunk-{rank}",
        text=text,
        source=FilingEvidenceSource(
            document=FilingDocumentVersion(
                document_id="doc-1", content_sha256="a" * 64
            ),
            accession_number="0000000123-26-000001",
            filename="report.htm",
            form="10-Q",
            source_url="https://www.sec.gov/Archives/edgar/data/123/1/report.htm",
            published_at=AS_OF - timedelta(days=1),
            report_period_end=date(2026, 6, 30),
            section_path=["Note 3. Revenue"],
            source_locator=f"body > table:nth-of-type({rank})",
        ),
    )


def _bundle(excerpts: list[FilingEvidenceExcerpt]) -> FilingEvidenceBundle:
    return FilingEvidenceBundle(
        request=_request(),
        parser_version="p1",
        splitter_version="s1",
        embedding_version="e1",
        excerpts=excerpts,
    )


class _Counter:
    count_kind: Literal["local_tokenizer"] = "local_tokenizer"
    version = "test-counter-v1"

    def count_text(self, text: str) -> int:
        return len(text)

    def count_prompt(self, prompt: str) -> int:
        return len(prompt)


def _packer(window: int) -> FilingAnswerContextBuilder:
    return FilingAnswerContextBuilder(
        _Counter(),
        ThesisFilingPromptBuilder(),
        context_window_tokens=window,
        reserved_output_tokens=10,
        safety_margin_tokens=0,
    )


class _SectionPrompt:
    version = "section-v1"

    def __init__(self, preamble: str) -> None:
        self.preamble = preamble

    def render(self, formatted_context: str) -> str:
        return f"{self.preamble}\n{formatted_context}"


def _fact(concept: str) -> CompanyFactEvidence:
    return CompanyFactEvidence(
        evidence_id=f"sec-fact:0000000123:{concept}",
        url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000000123.json",
        retrieved_at=AS_OF,
        accession_number="0000000123-26-000001",
        filed_on=date(2026, 2, 1),
        taxonomy="us-gaap",
        concept=concept,
        unit="USD",
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
        value=100.0,
    )


class _Draft(BaseModel):
    summary: ThesisClaim
    details: list[ThesisClaim]


def test_packer_measures_the_supplied_section_prompt() -> None:
    excerpts = [_excerpt(1, "x" * 100), _excerpt(2, "y" * 100)]
    short = _SectionPrompt("p" * 10)
    packer = _packer(window=10 + 1 + 400)
    assert len(packer.pack(_bundle(excerpts), prompt=short).citations) == 2

    # Same budget, longer instructions: only one excerpt fits the real prompt.
    long = _SectionPrompt("p" * 200)
    packed = packer.pack(_bundle(excerpts), prompt=long)
    assert list(packed.citations) == ["E1"]
    assert packed.prompt_version == "section-v1"
    assert packed.budget.prompt_tokens_estimated <= packed.budget.input_limit_tokens


def test_build_still_packs_for_the_filing_answer_prompt() -> None:
    packed = _packer(window=5000).build(
        _bundle([_excerpt(1, "Revenue rose.")]), task="answer"
    )
    assert packed.prompt_version == ThesisFilingPromptBuilder.version
    assert list(packed.citations) == ["E1"]


def test_prompt_evidence_resolves_labels_and_removes_unsupplied_ones() -> None:
    packed = _packer(window=5000).build(
        _bundle([_excerpt(1, "Revenue rose."), _excerpt(2, "Costs rose.")]),
        task="answer",
    )
    registry = PromptEvidence.from_packed_context(packed, retrieved_at=AS_OF)
    fact_labels = registry.add_company_facts([_fact("Revenues"), _fact("Revenues")])
    assert fact_labels == {"sec-fact:0000000123:Revenues": "F1"}
    assert registry.labels == ["E1", "E2", "F1"]

    draft = _Draft(
        summary=ThesisClaim(text="Revenue rose.", evidence_ids=["E1", "F1"]),
        details=[ThesisClaim(text="Invented.", evidence_ids=["E9", "E1"])],
    )
    assert registry.unknown_labels(draft) == {"E9"}
    resolved, cited, notes = registry.resolve(draft)

    assert resolved.summary.evidence_ids == [
        filing_evidence_id("chunk-1"),
        "sec-fact:0000000123:Revenues",
    ]
    assert resolved.details[0].evidence_ids == [filing_evidence_id("chunk-1")]
    assert {record.evidence_id for record in cited} == {
        filing_evidence_id("chunk-1"),
        "sec-fact:0000000123:Revenues",
    }
    assert notes == ["removed citation to unsupplied evidence label E9"]
    filing = next(record for record in cited if record.kind == "filing")
    assert filing.retrieved_at == AS_OF
    assert filing.passage_locator == "body > table:nth-of-type(1)"


class _ScriptedModel:
    def __init__(self, *responses: Any) -> None:
        self.responses = list(responses)
        self.prompts: list[str] = []
        self.schemas: list[type] = []

    async def generate(self, message: str, *, response_schema: Any) -> Any:
        self.prompts.append(message)
        self.schemas.append(response_schema)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response_schema.model_validate(response)


def _registry() -> PromptEvidence:
    registry = PromptEvidence()
    registry.add_company_facts([_fact("Revenues")])
    return registry


VALID = {"summary": {"text": "Revenue rose.", "evidence_ids": ["F1"]}, "details": []}
INVENTED = {"summary": {"text": "Revenue rose.", "evidence_ids": ["E4"]}, "details": []}


async def test_generation_enforces_schema_on_every_call() -> None:
    model = _ScriptedModel({"summary": {"text": "x"}}, VALID)
    result = await generate_section(
        model, "prompt", _Draft, _registry(), stage="overview", policy=POLICY
    )
    assert result.draft.summary.evidence_ids == ["F1"]
    assert model.schemas == [_Draft, _Draft]
    assert "failed validation" in model.prompts[1]
    assert result.notes == ["overview: retried after schema failure"]


async def test_generation_fails_after_one_schema_retry() -> None:
    model = _ScriptedModel({"summary": {"text": "x"}}, {"details": []})
    with pytest.raises(ServiceError, match="invalid structured output"):
        await generate_section(
            model, "prompt", _Draft, _registry(), stage="overview", policy=POLICY
        )


async def test_generation_retries_once_with_valid_labels_then_keeps_draft() -> None:
    model = _ScriptedModel(INVENTED, INVENTED)
    result = await generate_section(
        model, "prompt", _Draft, _registry(), stage="risks", policy=POLICY
    )
    assert len(model.prompts) == 2
    assert "Cite only these labels: F1" in model.prompts[1]
    assert result.draft.summary.evidence_ids == ["E4"]
    assert result.notes == ["risks: retried after citing unsupplied labels E4"]


async def test_generation_retries_infrastructure_errors_with_a_limit() -> None:
    error = httpx.ConnectError("refused")
    model = _ScriptedModel(error, VALID)
    result = await generate_section(
        model, "prompt", _Draft, _registry(), stage="overview", policy=POLICY
    )
    assert result.notes == []

    model = _ScriptedModel(error, error, error)
    with pytest.raises(ServiceError, match="model call failed"):
        await generate_section(
            model, "prompt", _Draft, _registry(), stage="overview", policy=POLICY
        )
    assert len(model.prompts) == 3
