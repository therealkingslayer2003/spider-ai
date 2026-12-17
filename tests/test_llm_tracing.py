"""Plain-text LLM traces: reasoning capture, stage labels, per-run files."""

import asyncio
from unittest.mock import AsyncMock

import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_ollama import ChatOllama
from pydantic import BaseModel

from app.agents.asset_thesis.runner import AssetThesisGraphRunner
from app.domain.schemas.asset_thesis import AssetThesisRequest
from app.llm.ollama_client import OllamaChatClient
from app.llm.tracing import llm_stage, llm_trace, record_llm_call


class Answer(BaseModel):
    answer: str


def reply(content: str, reasoning: str | None = None) -> ChatResult:
    kwargs = {"reasoning_content": reasoning} if reasoning else {}
    message = AIMessage(content=content, additional_kwargs=kwargs)
    return ChatResult(generations=[ChatGeneration(message=message)])


@pytest.fixture
def model_call(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    call = AsyncMock()
    monkeypatch.setattr(ChatOllama, "_agenerate", call)
    return call


async def test_structured_call_writes_stage_reasoning_output_and_prompt(
    tmp_path, model_call
):
    model_call.return_value = reply('{"answer": "yes"}', reasoning="17 has no divisors")
    trace = tmp_path / "MA.txt"
    with llm_trace(trace), llm_stage("risks"):
        result = await OllamaChatClient().generate(
            "Is 17 prime?", response_schema=Answer
        )

    assert result == Answer(answer="yes")
    text = trace.read_text()
    assert "stage: risks" in text
    assert "--- reasoning ---\n17 has no divisors" in text
    assert '"answer": "yes"' in text
    assert "--- prompt ---\nIs 17 prime?" in text


async def test_parse_failures_still_raise_and_are_traced(tmp_path, model_call):
    model_call.return_value = reply("not json", reasoning="thinking")
    trace = tmp_path / "MA.txt"
    with llm_trace(trace), pytest.raises(OutputParserException):
        await OllamaChatClient().generate("Q", response_schema=Answer)

    text = trace.read_text()
    assert "error: OutputParserException" in text
    assert "--- output ---\nnot json" in text


async def test_no_trace_outside_a_run(tmp_path, model_call):
    model_call.return_value = reply('{"answer": "yes"}')
    await OllamaChatClient().generate("Q", response_schema=Answer)
    assert not list(tmp_path.iterdir())


async def test_parallel_stages_write_whole_records(tmp_path):
    trace = tmp_path / "run.txt"

    async def call(stage: str) -> None:
        with llm_stage(stage):
            await record_llm_call(
                model="m", prompt="p" * 5000, seconds=1, reasoning=stage, output="o"
            )

    with llm_trace(trace):
        await asyncio.gather(*(call(f"stage-{i}") for i in range(8)))

    records = trace.read_text().split("=" * 80 + "\n")[1:]
    assert len(records) == 8
    for record in records:
        stage = record.splitlines()[0].removeprefix("stage: ")
        assert f"--- reasoning ---\n{stage}\n" in record


async def test_runner_opens_one_trace_per_run(tmp_path):
    seen = []

    class Graph:
        async def ainvoke(self, state):
            with llm_stage("overview"):
                await record_llm_call(
                    model="m", prompt="p", seconds=0, reasoning="r", output="o"
                )
            seen.append(state)
            return {}

    runner = AssetThesisGraphRunner(thesis_graph=Graph(), trace_dir=tmp_path)  # type: ignore[arg-type]
    with pytest.raises(Exception, match="generation failed"):
        await runner.run(AssetThesisRequest(asset="MA", asset_type="stock"))

    (trace,) = tmp_path.glob("thesis_MA_*.txt")
    assert "stage: overview" in trace.read_text()
