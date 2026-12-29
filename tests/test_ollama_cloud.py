import json
from unittest.mock import AsyncMock

import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_ollama import ChatOllama
from pydantic import BaseModel

from app.llm.ollama_client import OllamaChatClient, runs_in_cloud


class Reply(BaseModel):
    answer: str


def _result(content: str) -> ChatResult:
    return ChatResult(generations=[ChatGeneration(message=AIMessage(content=content))])


@pytest.fixture
def model_call(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    call = AsyncMock()
    monkeypatch.setattr(ChatOllama, "_agenerate", call)
    return call


def test_only_cloud_names_are_cloud_models():
    assert runs_in_cloud("gpt-oss:20b-cloud")
    assert runs_in_cloud("glm-5.2:cloud")
    assert not runs_in_cloud("gpt-oss:20b")


async def test_the_format_goes_into_the_prompt(model_call):
    model_call.return_value = _result('```json\n{"answer": "yes"}\n```')

    reply = await OllamaChatClient(model="x:1b-cloud").generate(
        "Q", response_schema=Reply
    )

    assert reply == Reply(answer="yes")
    prompt = model_call.await_args.args[0][0].content
    assert prompt.startswith("Q\n\n")
    assert json.dumps(Reply.model_json_schema()) in prompt
    assert "format" not in model_call.await_args.kwargs


async def test_an_empty_or_wrong_reply_is_asked_for_again(model_call):
    model_call.side_effect = [
        _result(""),
        _result('{"other": 1}'),
        _result('{"answer": "yes"}'),
    ]

    client = OllamaChatClient(model="x:1b-cloud")
    assert await client.generate("Q", response_schema=Reply) == Reply(answer="yes")
    assert model_call.await_count == 3


async def test_it_gives_up_after_the_set_number_of_attempts(model_call):
    model_call.return_value = _result("")
    client = OllamaChatClient(model="x:1b-cloud")

    with pytest.raises(OutputParserException, match="No valid reply"):
        await client.generate("Q", response_schema=Reply)
    assert model_call.await_count == client._settings.ollama_cloud_reply_attempts


async def test_a_local_model_keeps_the_enforced_format(model_call):
    model_call.return_value = _result('{"answer": "yes"}')

    await OllamaChatClient(model="x:1b").generate("Q", response_schema=Reply)
    assert model_call.await_args.kwargs["format"] == Reply.model_json_schema()
