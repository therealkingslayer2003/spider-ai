"""A model client that hands each prompt to someone else through files.

It lets a model without an API in this project answer the production prompts:
the prompt and its JSON schema are written to a folder, and the answer is read
back and validated exactly like a local model's answer.
"""

import asyncio
import json
from pathlib import Path

from pydantic import BaseModel

from app.llm.base import BaseChatModelClient

_POLL_SECONDS = 1.0


class RelayChatClient(BaseChatModelClient):
    """Writes ``NN.prompt.md`` and waits for ``NN.answer.json``."""

    def __init__(self, folder: Path, *, timeout_seconds: float) -> None:
        self._folder = folder
        self._timeout = timeout_seconds
        self._count = 0
        folder.mkdir(parents=True, exist_ok=True)

    async def generate(
        self,
        message: str,
        *,
        response_schema: type[BaseModel] | None = None,
        system: str | None = None,
    ) -> str | BaseModel:
        self._count += 1
        name = f"{self._count:02d}"
        text = f"{system}\n\n{message}" if system else message
        if response_schema is not None:
            schema = json.dumps(response_schema.model_json_schema(), indent=1)
            text += f"\n\n## Answer format\nOne JSON object with this schema:\n{schema}"
        answer = self._folder / f"{name}.answer.json"
        # The prompt appears only when complete, so a reader never sees half of it.
        draft = self._folder / f"{name}.prompt.tmp"
        draft.write_text(text)
        draft.rename(self._folder / f"{name}.prompt.md")
        waited = 0.0
        while not answer.exists():
            if waited >= self._timeout:
                raise TimeoutError(f"No answer to {name}.prompt.md")
            await asyncio.sleep(_POLL_SECONDS)
            waited += _POLL_SECONDS
        raw = answer.read_text()
        if response_schema is None:
            return raw
        return response_schema.model_validate_json(raw)
