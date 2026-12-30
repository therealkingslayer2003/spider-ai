import logging
import time
from typing import cast, overload

from langchain_core.exceptions import OutputParserException
from langchain_ollama import ChatOllama
from pydantic import BaseModel

from app.core.config import get_settings
from app.llm.base import BaseChatModelClient

logger = logging.getLogger(__name__)


class JudgeOutputError(OutputParserException):
    """A reply that did not parse, with the reasoning and text it did contain."""

    def __init__(self, message: str, *, reasoning: str | None, raw_output: str):
        super().__init__(message)
        self.reasoning = reasoning
        self.raw_output = raw_output


class EvalOllamaClient(BaseChatModelClient):
    def __init__(
        self,
        *,
        model: str,
        base_url: str,
        temperature: float = 0.0,
        num_ctx: int | None = None,
        num_predict: int | None = None,
        reasoning: bool | str | None = None,
    ) -> None:
        if num_ctx is not None and num_ctx <= 0:
            raise ValueError("Judge context window must be positive")
        if num_predict is not None and num_predict <= 0:
            raise ValueError("Judge output limit must be positive")
        self._settings = get_settings()
        self._model_name = model
        self.num_ctx = num_ctx
        self.num_predict = num_predict
        self.reasoning = reasoning
        self._llm = ChatOllama(
            model=model,
            base_url=base_url,
            temperature=temperature,
            num_ctx=num_ctx,
            num_predict=num_predict,
            reasoning=reasoning,
        )

    @overload
    async def generate(self, message: str, *, response_schema: None = None) -> str: ...

    @overload
    async def generate[T: BaseModel](
        self, message: str, *, response_schema: type[T]
    ) -> T: ...

    async def generate(
        self,
        message: str,
        *,
        response_schema: type[BaseModel] | None = None,
    ) -> str | BaseModel:
        started = time.perf_counter()
        if self._settings.app_log_flow_steps:
            logger.info(
                "eval.judge.llm.start model=%s prompt_chars=%s",
                self._model_name,
                len(message),
            )
        if self._settings.app_log_llm_prompts:
            logger.debug(
                "eval.judge.llm.prompt model=%s prompt=%s",
                self._model_name,
                self._preview(message),
            )
        try:
            output: str | BaseModel
            if response_schema is not None:
                structured_model = self._llm.with_structured_output(response_schema)
                output = cast(BaseModel, await structured_model.ainvoke(message))
            else:
                response = await self._llm.ainvoke(message)
                output = str(response.content)
        except Exception:
            logger.exception(
                "eval.judge.llm.failed model=%s duration_seconds=%.3f",
                self._model_name,
                time.perf_counter() - started,
            )
            raise
        if self._settings.app_log_flow_steps:
            logger.info(
                "eval.judge.llm.success model=%s output_type=%s duration_seconds=%.3f",
                self._model_name,
                type(output).__name__,
                time.perf_counter() - started,
            )
        if self._settings.app_log_llm_outputs:
            preview_text = (
                output.model_dump_json() if isinstance(output, BaseModel) else output
            )
            logger.debug(
                "eval.judge.llm.output model=%s output=%s",
                self._model_name,
                self._preview(preview_text),
            )
        return output

    async def generate_with_reasoning[T: BaseModel](
        self, message: str, *, response_schema: type[T]
    ) -> tuple[T, str | None]:
        """Structured output plus the model's reasoning, when it returns any.

        ``include_raw`` keeps the reply message, where a thinking model puts its
        reasoning; parse failures are re-raised like ``generate`` raises them.
        """
        structured = self._llm.with_structured_output(response_schema, include_raw=True)
        result = await structured.ainvoke(message)
        raw = result["raw"]
        reasoning = raw.additional_kwargs.get("reasoning_content")
        if result["parsing_error"] is not None or result["parsed"] is None:
            # Keep what the model did produce, so a failed call can be read.
            raise JudgeOutputError(
                str(result["parsing_error"] or "The judge returned no output."),
                reasoning=reasoning,
                raw_output=str(raw.content),
            )
        return response_schema.model_validate(result["parsed"]), reasoning

    @property
    def model_name(self) -> str:
        return self._model_name

    def _preview(self, value: str) -> str:
        max_chars = self._settings.app_log_preview_chars
        if len(value) <= max_chars:
            return value
        return value[: max_chars - 3].rstrip() + "..."
