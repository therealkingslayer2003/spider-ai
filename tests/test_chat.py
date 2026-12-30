from datetime import date
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.composition.chat import get_chat_service
from app.core.exceptions import ServiceError
from app.main import app
from app.workflows.chat.service import ChatService, answer_text
from app.workflows.sec_analyst.analyst import CompanyAnswer
from app.workflows.sec_analyst.schemas import AnswerFact, AnswerSource, SecAnswer


@pytest.fixture
def mock_llm() -> AsyncMock:
    client = AsyncMock()
    client.generate.return_value = "Test answer"
    return client


@pytest.mark.asyncio
async def test_chat_returns_answer(mock_llm: AsyncMock) -> None:
    service = ChatService(llm_client=mock_llm)
    result = await service.chat(message="Explain NVDA briefly")
    assert result["answer"] == "Test answer"


@pytest.mark.asyncio
async def test_chat_returns_model_name(mock_llm: AsyncMock) -> None:
    service = ChatService(llm_client=mock_llm)
    result = await service.chat(message="Explain NVDA briefly")
    assert "model" in result
    assert isinstance(result["model"], str)


@pytest.mark.asyncio
async def test_chat_includes_message_in_prompt(mock_llm: AsyncMock) -> None:
    service = ChatService(llm_client=mock_llm)
    await service.chat(message="What is NVDA?")
    prompt_sent = mock_llm.generate.call_args[0][0]
    assert "What is NVDA?" in prompt_sent


@pytest.mark.asyncio
async def test_chat_includes_asset_in_prompt_when_provided(mock_llm: AsyncMock) -> None:
    service = ChatService(llm_client=mock_llm)
    await service.chat(message="Tell me more", asset="NVDA")
    prompt_sent = mock_llm.generate.call_args[0][0]
    assert "NVDA" in prompt_sent


@pytest.mark.asyncio
async def test_chat_no_asset_context_when_asset_is_none(mock_llm: AsyncMock) -> None:
    service = ChatService(llm_client=mock_llm)
    await service.chat(message="Hello", asset=None)
    prompt_sent = mock_llm.generate.call_args[0][0]
    assert "Asset:" not in prompt_sent


@pytest.mark.asyncio
async def test_chat_calls_llm_exactly_once(mock_llm: AsyncMock) -> None:
    service = ChatService(llm_client=mock_llm)
    await service.chat(message="Hello")
    mock_llm.generate.assert_awaited_once()


FILING_ANSWER = SecAnswer(
    status="partial_evidence",
    facts=[AnswerFact(text="Sales rose 5%.", sources=[1])],
    reading="Demand could be recovering.",
    missing="Sales by country.",
    sources=[
        AnswerSource(
            number=1,
            form="8-K",
            exhibit="EX-99.1",
            filed=date(2026, 10, 28),
            section=None,
            url="https://www.sec.gov/a.htm",
            excerpt="Sales rose 5%.",
        )
    ],
)


async def test_company_question_is_answered_from_filings(mock_llm: AsyncMock) -> None:
    analyst = AsyncMock()
    analyst.answer.return_value = CompanyAnswer("Test Inc", FILING_ANSWER)
    service = ChatService(mock_llm, analyst)
    app.dependency_overrides[get_chat_service] = lambda: service
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            reply = await client.post(
                "/api/v1/chat", json={"message": "Are sales up?", "asset": "TEST"}
            )
            analyst.answer.side_effect = ServiceError("SEC request failed")
            failed = await client.post(
                "/api/v1/chat", json={"message": "Are sales up?", "asset": "TEST"}
            )
    finally:
        app.dependency_overrides.clear()
    body = reply.json()
    assert body["answer"] == (
        "Sales rose 5%. [1]\n\n"
        "Our reading: Demand could be recovering.\n\n"
        "Not in the filings: Sales by country.\n\n"
        "Sources:\n[1] 8-K EX-99.1, filed 2026-10-28: https://www.sec.gov/a.htm"
    )
    assert (body["company"], body["status"]) == ("Test Inc", "partial_evidence")
    assert body["sources"][0]["excerpt"] == "Sales rose 5%."
    assert (failed.status_code, failed.json()["detail"]) == (502, "SEC request failed")
    mock_llm.generate.assert_not_awaited()


async def test_a_judgement_is_said_before_the_facts() -> None:
    said = "The filings do not settle this."
    fact = AnswerFact(candidate="Growth", text="Sales rose 5%.", sources=[1])
    text = answer_text(
        FILING_ANSWER.model_copy(update={"judgement": said, "facts": [fact]})
    )
    assert text.startswith(f"{said}\n\nGrowth: Sales rose 5%. [1]")


async def test_asset_without_sec_filings_uses_plain_chat(mock_llm: AsyncMock) -> None:
    analyst = AsyncMock()
    analyst.answer.return_value = None
    result = await ChatService(mock_llm, analyst).chat("Outlook?", asset="XYZQ")
    assert result["answer"] == "Test answer"
    assert "sources" not in result
