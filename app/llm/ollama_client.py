import logging
import time
from typing import cast, overload

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_ollama import ChatOllama
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.llm.base import BaseChatModelClient
from app.llm.tracing import record_llm_call, tracing_active

logger = logging.getLogger(__name__)


class OllamaChatClient(BaseChatModelClient):
    def __init__(
        self,
        *,
        reasoning: bool | str | None = None,
        model: str | None = None,
        num_ctx: int | None = None,
        num_predict: int | None = None,
        can_think: bool = True,
    ) -> None:
        """The chat model from ``.env`` unless a task names its own.

        ``reasoning=False`` suits copying tasks, where thinking only adds time.
        Models with levels, such as gpt-oss, also take "low", "medium" or "high".
        ``can_think=False`` leaves the option out: Ollama rejects it for models
        without a thinking switch.
        """
        self._settings = get_settings()
        if reasoning is None:
            reasoning = self._settings.ollama_chat_reasoning
        self._model_name = model or self._settings.ollama_chat_model
        if reasoning is True:
            reasoning = reasoning_level(self._model_name, self._settings)
        self._llm = ChatOllama(
            model=self._model_name,
            base_url=self._settings.ollama_base_url,
            num_ctx=num_ctx or self._settings.ollama_num_ctx,
            num_predict=num_predict or self._settings.ollama_num_predict,
            reasoning=reasoning if can_think else None,
            **sampling(self._model_name, self._settings),
        )

    @overload
    async def generate(
        self,
        message: str,
        *,
        response_schema: None = None,
        system: str | None = None,
    ) -> str: ...

    @overload
    async def generate[T: BaseModel](
        self, message: str, *, response_schema: type[T], system: str | None = None
    ) -> T: ...

    async def generate(
        self,
        message: str,
        *,
        response_schema: type[BaseModel] | None = None,
        system: str | None = None,
    ) -> str | BaseModel:
        messages: str | list[BaseMessage] = (
            [SystemMessage(system), HumanMessage(message)] if system else message
        )
        traced = f"{system}\n\n{message}" if system else message
        if self._settings.app_log_flow_steps:
            logger.info(
                "llm.generate.start model=%s prompt_chars=%s",
                self._model_name,
                len(message),
            )

        if self._settings.app_log_llm_prompts:
            logger.debug(
                "llm.generate.prompt model=%s prompt=%s",
                self._model_name,
                self._preview(message),
            )

        started = time.perf_counter()
        raw: BaseMessage | None = None
        try:
            output: str | BaseModel
            if response_schema is not None:
                # include_raw keeps the reply message, which carries reasoning;
                # parse failures are re-raised so callers see the same errors.
                structured_model = self._llm.with_structured_output(
                    response_schema, include_raw=True
                )
                result = await structured_model.ainvoke(messages)
                raw = result["raw"]
                if result["parsing_error"] is not None:
                    raise result["parsing_error"]
                if result["parsed"] is None:
                    raise OutputParserException("The model returned no output.")
                output = cast(BaseModel, result["parsed"])
            else:
                raw = await self._llm.ainvoke(messages)
                output = str(raw.content)
        except Exception as exc:
            logger.exception("llm.generate.failed model=%s", self._model_name)
            await self._trace(traced, started, raw, None, error=repr(exc))
            raise
        await self._trace(traced, started, raw, output)

        if self._settings.app_log_flow_steps:
            logger.info(
                "llm.generate.success model=%s output_type=%s",
                self._model_name,
                type(output).__name__,
            )

        if self._settings.app_log_llm_outputs:
            preview_text = (
                output.model_dump_json() if isinstance(output, BaseModel) else output
            )
            logger.debug(
                "llm.generate.output model=%s output=%s",
                self._model_name,
                self._preview(preview_text),
            )

        return output

    async def _trace(
        self,
        prompt: str,
        started: float,
        raw: BaseMessage | None,
        output: str | BaseModel | None,
        *,
        error: str | None = None,
    ) -> None:
        if not tracing_active():
            return
        if isinstance(output, BaseModel):
            text: str | None = output.model_dump_json(indent=2)
        elif output is None and raw is not None:
            text = str(raw.content)
        else:
            text = output
        reasoning = raw.additional_kwargs.get("reasoning_content") if raw else None
        await record_llm_call(
            model=self._model_name,
            prompt=prompt,
            seconds=time.perf_counter() - started,
            reasoning=reasoning,
            output=text,
            error=error,
        )

    @property
    def model_name(self) -> str:
        return self._model_name

    def _preview(self, value: str) -> str:
        max_chars = self._settings.app_log_preview_chars

        if len(value) <= max_chars:
            return value

        return value[: max_chars - 3].rstrip() + "..."


def reasoning_level(model: str, settings: Settings) -> bool | str:
    """A model that thinks in levels gets its configured level for ``True``."""
    prefixes = [p for p in settings.ollama_reasoning_levels if model.startswith(p)]
    if not prefixes:
        return True
    return settings.ollama_reasoning_levels[max(prefixes, key=len)]


def sampling(model: str, settings: Settings) -> dict[str, float]:
    """The sampling a model's makers recommend; thinking models loop when too cold."""
    prefixes = [p for p in settings.ollama_sampling if model.startswith(p)]
    if not prefixes:
        return {"temperature": settings.ollama_temperature}
    return dict(settings.ollama_sampling[max(prefixes, key=len)])
