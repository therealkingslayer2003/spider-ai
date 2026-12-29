import json
import logging
import time
from typing import cast, overload

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import BaseMessage
from langchain_ollama import ChatOllama
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.llm.base import BaseChatModelClient
from app.llm.json_parser import parse_llm_json
from app.llm.tracing import record_llm_call, tracing_active

logger = logging.getLogger(__name__)

_REPLY_FORMAT = (
    "\n\nReply with one JSON object and nothing else. "
    "It must follow this JSON schema:\n"
)


def runs_in_cloud(model: str) -> bool:
    """Ollama names its hosted models ``gpt-oss:20b-cloud`` or ``glm-5.2:cloud``."""
    return model.endswith(("-cloud", ":cloud"))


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
        self._llm = ChatOllama(
            model=self._model_name,
            base_url=self._settings.ollama_base_url,
            temperature=self._settings.ollama_temperature,
            num_ctx=num_ctx or self._settings.ollama_num_ctx,
            num_predict=num_predict or self._settings.ollama_num_predict,
            reasoning=reasoning if can_think else None,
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
        if response_schema is not None and runs_in_cloud(self._model_name):
            return await self._generate_in_cloud(message, response_schema)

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
                result = await structured_model.ainvoke(message)
                raw = result["raw"]
                if result["parsing_error"] is not None:
                    raise result["parsing_error"]
                if result["parsed"] is None:
                    raise OutputParserException("The model returned no output.")
                output = cast(BaseModel, result["parsed"])
            else:
                raw = await self._llm.ainvoke(message)
                output = str(raw.content)
        except Exception as exc:
            logger.exception("llm.generate.failed model=%s", self._model_name)
            await self._trace(message, started, raw, None, error=repr(exc))
            raise
        await self._trace(message, started, raw, output)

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

    async def _generate_in_cloud[T: BaseModel](
        self, message: str, schema: type[T]
    ) -> T:
        """Ollama's cloud ignores ``format``, so the prompt asks and this checks.

        An empty or malformed reply is asked for again: it says nothing about the
        question, so it must not use up the caller's one informed retry.
        """
        prompt = message + _REPLY_FORMAT + json.dumps(schema.model_json_schema())
        attempts = self._settings.ollama_cloud_reply_attempts
        problem: ValueError | None = None
        for attempt in range(1, attempts + 1):
            reply = await self.generate(prompt)
            try:
                return schema.model_validate(parse_llm_json(reply))
            except (json.JSONDecodeError, ValidationError) as exc:
                problem = exc
                logger.warning(
                    "llm.cloud.bad_reply model=%s attempt=%d reply_chars=%d",
                    self._model_name,
                    attempt,
                    len(reply),
                )
        raise OutputParserException(
            f"No valid reply in {attempts} attempts: {problem}"
        ) from problem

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
