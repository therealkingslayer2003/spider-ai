from fastapi import APIRouter, Depends, HTTPException, status

from app.composition.chat import get_chat_service
from app.core.exceptions import ServiceError
from app.workflows.chat.schemas import ChatRequest, ChatResponse
from app.workflows.chat.service import ChatService

router = APIRouter()


@router.post(
    "",
    response_model=ChatResponse,
    responses={502: {"description": "The filings could not be read or answered."}},
)
async def chat(
    request: ChatRequest,
    service: ChatService = Depends(get_chat_service),
) -> ChatResponse:
    try:
        result = await service.chat(message=request.message, asset=request.asset)
    except ServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)
        ) from exc

    return ChatResponse(**result)
