import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import get_services
from app.core.container import ServiceContainer
from app.db.session import get_db
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.llm_service import LLMNotConfiguredError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["Conversational RAG"])


@router.post(
    "",
    response_model=ChatResponse,
    summary="Ask a question or submit an interview booking through multi-turn chat",
)
def chat(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    services: ServiceContainer = Depends(get_services),
) -> ChatResponse:
    try:
        return services.rag.chat(
            db=db,
            session_id=payload.session_id,
            message=payload.message.strip(),
            top_k=payload.top_k,
        )
    except LLMNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Conversational RAG request failed")
        raise HTTPException(
            status_code=503,
            detail=(
                "Chat service is temporarily unavailable. "
                "Verify Redis, Qdrant, and LLM configuration."
            ),
        ) from exc
