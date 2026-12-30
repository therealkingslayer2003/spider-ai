"""The chat service of the API."""

from fastapi import Depends

from app.composition.sec_analyst import get_sec_analyst
from app.composition.shared import get_ollama_client
from app.core.config import get_settings
from app.llm.ollama_client import OllamaChatClient
from app.workflows.chat.service import ChatService


def get_chat_service(
    llm_client: OllamaChatClient = Depends(get_ollama_client),
) -> ChatService:
    return ChatService(
        llm_client=llm_client,
        analyst=get_sec_analyst(),
        analyst_model=get_settings().sec_analyst_answer_model,
    )
