"""Ragas 0.4 structured LLM interface backed by the project's judge client."""

from typing import TypeVar

from pydantic import BaseModel
from ragas.llms.base import InstructorBaseRagasLLM

from app.llm.base import BaseChatModelClient

T = TypeVar("T", bound=BaseModel)


class ProjectRagasLLM(InstructorBaseRagasLLM):
    def __init__(self, client: BaseChatModelClient) -> None:
        self._client = client

    def generate(self, prompt: str, response_model: type[T]) -> T:
        raise RuntimeError("The Thesis evaluator uses Ragas async scoring only")

    async def agenerate(self, prompt: str, response_model: type[T]) -> T:
        response = await self._client.generate(prompt, response_schema=response_model)
        return response_model.model_validate(response)
