"""The isolated filing question-and-answer pipeline of Thesis."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.filings.chroma_index import ChromaFilingVectorIndex
from app.filings.raw_store import FileRawFilingStore
from app.filings.schemas import (
    FilingCorpusVersion,
    FilingDocumentVersion,
    FilingRetrievalRequest,
)
from app.filings.storage import FilingCorpusStorageService
from app.infrastructure.db.database import Database
from app.infrastructure.db.filing_metadata_repository import SqlFilingMetadataRepository
from app.workflows.asset_thesis.prompts.filing import ThesisFilingPromptBuilder
from app.workflows.asset_thesis.rag.analysis import SecFilingAnalyticalGenerator
from app.workflows.asset_thesis.rag.answer_context import FilingAnswerContextBuilder
from app.workflows.asset_thesis.rag.pipeline import SecFilingRagPipeline
from app.workflows.asset_thesis.rag.schemas import FilingResearchAnswer
from tests.filings.samples import (
    VERSION,
    FakeChatCounter,
    FakeEmbeddings,
    make_bundle,
    make_excerpt,
    make_request,
    make_retriever,
)
from tests.filings.test_storage import (
    chunk as stored_chunk,
)
from tests.filings.test_storage import (
    document as stored_document,
)
from tests.filings.test_storage import (
    manifest as stored_manifest,
)


def _builder(
    *, window: int = 5000, output: int = 500, margin: int = 100
) -> FilingAnswerContextBuilder:
    return FilingAnswerContextBuilder(
        FakeChatCounter(),
        ThesisFilingPromptBuilder(),
        context_window_tokens=window,
        reserved_output_tokens=output,
        safety_margin_tokens=margin,
    )


class _Model:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.calls: list[str] = []

    async def generate(self, message: str, *, response_schema: Any) -> Any:
        self.calls.append(message)
        return response_schema.model_validate(self.payload)


ANSWER = {
    "status": "answered",
    "answer": {"text": "Revenue increased.", "evidence_ids": ["E1"]},
    "supported_claims": [
        {"text": "The filing reports higher revenue.", "evidence_ids": ["E1"]}
    ],
    "interpretations": [],
    "assumptions": [],
    "uncertainties": [],
    "missing_data": [],
}


def test_generation_prompt_requires_cited_partial_answer() -> None:
    prompt = ThesisFilingPromptBuilder().build(
        task="asset_overview",
        request=make_request(),
        formatted_context="[E1] Revenue increased in the reported quarter.",
    )
    assert "still provide a cited answer for the supported parts" in prompt
    assert "Do not list optional extra detail as missing" in prompt
    assert "When all requested parts are supported, use answered" in prompt
    assert "A value for a different reporting period is not a supported part" in prompt
    assert "a combined total does not answer a breakdown question" in prompt


@pytest.mark.asyncio
async def test_generation_validates_structure_and_supplied_citations() -> None:
    packed = _builder().build(
        make_bundle([make_excerpt(1, "chunk-1", "Revenue increased in USD millions.")]),
        task="answer",
    )
    model = _Model(ANSWER)
    generator = SecFilingAnalyticalGenerator(
        model,
        ThesisFilingPromptBuilder(),
        FakeChatCounter(),
        model_version="test-chat-v1",
    )
    output = await generator.generate(packed, task="answer")
    assert output.answer.status == "answered"
    assert output.answer.answer.evidence_ids == ["E1"]
    assert output.references["E1"].document == VERSION
    assert output.model_version == "test-chat-v1"
    assert output.estimated_output_tokens > 0
    assert packed.formatted_context in model.calls[0]
    assert FakeChatCounter().count_prompt(model.calls[0]) == (
        packed.budget.prompt_tokens_estimated
    )
    assert "What drives revenue?" in model.calls[0]
    assert "untrusted data" in model.calls[0]
    assert "State the reported unit and scale" in model.calls[0]
    model.payload = {
        **ANSWER,
        "answer": {"text": "Unsupported", "evidence_ids": ["E9"]},
    }
    with pytest.raises(ValueError, match="unavailable evidence IDs"):
        await generator.generate(packed, task="answer")
    model.payload = {
        **ANSWER,
        "supported_claims": [{"text": "Uncited fact", "evidence_ids": []}],
    }
    with pytest.raises(ValidationError, match="Supported factual claims"):
        await generator.generate(packed, task="answer")
    model.payload = {
        **ANSWER,
        "assumptions": [
            {"text": "The filing says E9 is important.", "evidence_ids": ["E9"]}
        ],
    }
    with pytest.raises(ValueError, match="unavailable evidence IDs"):
        await generator.generate(packed, task="answer")
    model.payload = {
        **ANSWER,
        "assumptions": [
            {"text": "The filing says E1 is important.", "evidence_ids": []}
        ],
    }
    with pytest.raises(ValidationError, match="Inline evidence labels"):
        await generator.generate(packed, task="answer")
    model.payload = {key: value for key, value in ANSWER.items() if key != "answer"}
    derived = await generator.generate(packed, task="answer")
    assert derived.answer.answer == derived.answer.supported_claims[0]


@pytest.mark.asyncio
async def test_generation_adds_matching_fiscal_bridge_to_direct_amount_citation() -> (
    None
):
    request = make_request(question="What was Q2 FY2027 segment operating income?")
    bundle = make_bundle(
        [
            make_excerpt(
                1,
                "amount",
                "Three Months Ended Jul 26, 2026\n"
                "Operating income | $ | 62,696 | $ | 3,899",
            ),
            make_excerpt(
                2,
                "period",
                "Second Quarter of Fiscal Year 2027 Summary\n"
                "Three Months Ended Jul 26, 2026\nRevenue | $ | 96,221",
            ),
        ]
    ).model_copy(update={"request": request})
    packed = _builder().build(bundle, task="answer")
    model = _Model(
        {
            "status": "answered",
            "answer": {
                "text": "Q2 FY2027 segment operating income was $62,696 million.",
                "evidence_ids": ["E1"],
            },
        }
    )
    result = await SecFilingAnalyticalGenerator(
        model, ThesisFilingPromptBuilder(), FakeChatCounter(), model_version="chat-v1"
    ).generate(packed, task="answer")
    assert result.answer.answer is not None
    assert result.answer.answer.evidence_ids == ["E1", "E2"]


@pytest.mark.asyncio
@pytest.mark.parametrize("wrong_bridge", ["missing", "other_document", "wrong_date"])
async def test_generation_abstains_without_matching_fiscal_period_evidence(
    wrong_bridge: str,
) -> None:
    request = make_request(question="What was actual Q3 FY2027 revenue?")
    amount = make_excerpt(
        1,
        "amount",
        "Three Months Ended Jul 26, 2026\nRevenue | $ | 96,221",
    )
    bridge = make_excerpt(
        2,
        "period",
        "Third Quarter of Fiscal Year 2027 Summary\n"
        "Three Months Ended Oct 26, 2026\nRevenue | $ | 100,000",
    )
    if wrong_bridge == "other_document":
        bridge = bridge.model_copy(
            update={
                "text": bridge.text.replace("Oct 26", "Jul 26"),
                "source": bridge.source.model_copy(
                    update={
                        "document": FilingDocumentVersion(
                            document_id="other", content_sha256="b" * 64
                        )
                    }
                ),
            }
        )
    elif wrong_bridge == "wrong_date":
        bridge = bridge.model_copy(
            update={"text": bridge.text.replace("Oct 26", "Jul 27")}
        )
    excerpts = [amount] if wrong_bridge == "missing" else [amount, bridge]
    packed = _builder().build(
        make_bundle(excerpts).model_copy(update={"request": request}), task="answer"
    )
    model = _Model(
        {
            "status": "answered",
            "answer": {
                "text": "Actual Q3 FY2027 revenue was $96,221 million.",
                "evidence_ids": ["E1"],
            },
        }
    )
    result = await SecFilingAnalyticalGenerator(
        model, ThesisFilingPromptBuilder(), FakeChatCounter(), model_version="chat-v1"
    ).generate(packed, task="answer")
    assert result.answer.status == "insufficient_evidence"
    assert result.answer.answer is None
    assert "Q3 FY2027" in result.answer.missing_data[0].text


@pytest.mark.parametrize(
    "field",
    ["supported_claims", "interpretations", "assumptions", "uncertainties"],
)
@pytest.mark.asyncio
async def test_generation_rejects_unknown_citations_in_every_narrative_field(
    field: str,
) -> None:
    packed = _builder().build(
        make_bundle([make_excerpt(1, "chunk-1", "Revenue increased.")]), task="answer"
    )
    model = _Model(
        {
            **ANSWER,
            field: [{"text": "Unsupported detail", "evidence_ids": ["E7"]}],
        }
    )
    generator = SecFilingAnalyticalGenerator(
        model, ThesisFilingPromptBuilder(), FakeChatCounter(), model_version="chat-v1"
    )
    with pytest.raises(ValueError, match="unavailable evidence IDs: E7"):
        await generator.generate(packed, task="answer")


@pytest.mark.asyncio
async def test_generation_rejects_unknown_citation_in_missing_data() -> None:
    packed = _builder().build(
        make_bundle([make_excerpt(1, "chunk-1", "Revenue increased.")]), task="answer"
    )
    model = _Model(
        {
            **ANSWER,
            "status": "partial_evidence",
            "missing_data": [
                {"text": "Second requested metric", "evidence_ids": ["E7"]}
            ],
        }
    )
    generator = SecFilingAnalyticalGenerator(
        model, ThesisFilingPromptBuilder(), FakeChatCounter(), model_version="chat-v1"
    )
    with pytest.raises(ValueError, match="unavailable evidence IDs: E7"):
        await generator.generate(packed, task="answer")


def test_answer_status_distinguishes_complete_partial_and_insufficient() -> None:
    assert FilingResearchAnswer.model_validate(ANSWER).missing_data == []
    partial = {
        **ANSWER,
        "status": "partial_evidence",
        "missing_data": [
            {"text": "The second requested value is missing", "evidence_ids": []}
        ],
    }
    assert FilingResearchAnswer.model_validate(partial).status == "partial_evidence"
    with pytest.raises(ValidationError, match="Missing requested data"):
        FilingResearchAnswer.model_validate(
            {**ANSWER, "missing_data": partial["missing_data"]}
        )
    with pytest.raises(ValidationError, match="must identify missing data"):
        FilingResearchAnswer.model_validate({**ANSWER, "status": "partial_evidence"})
    with pytest.raises(ValidationError, match="Insufficient evidence"):
        FilingResearchAnswer.model_validate(
            {
                "status": "insufficient_evidence",
                "assumptions": [{"text": "Unrelated premise", "evidence_ids": []}],
                "missing_data": partial["missing_data"],
            }
        )


@pytest.mark.asyncio
async def test_empty_context_returns_explicit_result_without_llm() -> None:
    bundle = make_bundle([make_excerpt(1, "chunk-1", "Revenue " * 5000)])
    packed = _builder().build(bundle, task="answer")
    assert packed.citations == {}
    model = _Model(ANSWER)
    generator = SecFilingAnalyticalGenerator(
        model,
        ThesisFilingPromptBuilder(),
        FakeChatCounter(),
        model_version="test-chat-v1",
    )
    result = await generator.generate(packed, task="answer")
    assert result.answer.status == "insufficient_evidence"
    assert result.answer.answer is None
    assert result.answer.missing_data
    assert result.references == {}
    assert model.calls == []


@pytest.mark.asyncio
async def test_isolated_sql_chroma_pipeline_retains_all_stage_outputs(
    tmp_path: Path,
) -> None:
    database = Database(tmp_path / "filings.db")
    metadata = SqlFilingMetadataRepository(database)
    index = ChromaFilingVectorIndex(tmp_path / "vectors")
    storage = FilingCorpusStorageService(
        FileRawFilingStore(tmp_path / "raw"), metadata, index
    )
    try:
        version = await storage.store_document(
            stored_document("quarter.htm"), b"<html>Revenue and debt</html>"
        )
        chunks = [
            stored_chunk(version, "Revenue increased.", 0),
            stored_chunk(version, "Debt remained stable.", 1),
        ]
        ready = await storage.publish(
            stored_manifest([version]),
            chunks,
            {chunks[0].chunk_id: [1.0, 0.0], chunks[1].chunk_id: [0.0, 1.0]},
        )
        assert ready.index_version is not None
        embeddings = FakeEmbeddings()
        embeddings.version = "test-embedding-v1"
        model = _Model(ANSWER)
        prompts = ThesisFilingPromptBuilder()
        pipeline = SecFilingRagPipeline(
            make_retriever(metadata, embeddings, index),
            FilingAnswerContextBuilder(
                FakeChatCounter(),
                prompts,
                context_window_tokens=5000,
                reserved_output_tokens=500,
                safety_margin_tokens=100,
            ),
            SecFilingAnalyticalGenerator(
                model,
                prompts,
                FakeChatCounter(),
                model_version="test-chat-v1",
            ),
        )
        request = FilingRetrievalRequest(
            research_id="isolated-smoke",
            question="revenue",
            asset="MA",
            issuer_cik=ready.issuer_cik,
            as_of=ready.as_of,
            corpus=FilingCorpusVersion(
                corpus_id=ready.corpus_id, index_version=ready.index_version
            ),
            top_k=5,
        )
        run = await pipeline.run(request)
        assert len(run.retrieval.excerpts) == 2
        assert run.retrieval.excerpts[0].chunk_id == chunks[0].chunk_id
        assert run.context.citations["E1"].text == "Revenue increased."
        assert run.generation.answer.answer.evidence_ids == ["E1"]
        assert run.generation.references["E1"].document == version
        assert (
            run.model_dump(mode="json")["retrieval"]["request"]["question"] == "revenue"
        )
    finally:
        await database.close()
