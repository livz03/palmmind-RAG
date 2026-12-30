from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.schemas.chat import ChatResponse, SourceItem
from app.services.booking_service import (
    build_missing_fields_prompt,
    create_booking,
    is_booking_cancellation,
    is_booking_request,
    merge_and_validate_booking,
)
from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMService
from app.services.memory_service import RedisChatMemory
from app.services.vector_store import QdrantVectorStore


class RAGService:
    def __init__(
        self,
        settings: Settings,
        embeddings: EmbeddingService,
        vector_store: QdrantVectorStore,
        llm: LLMService,
        memory: RedisChatMemory,
    ) -> None:
        self.settings = settings
        self.embeddings = embeddings
        self.vector_store = vector_store
        self.llm = llm
        self.memory = memory

    def chat(
        self, db: Session, session_id: str | None, message: str, top_k: int | None
    ) -> ChatResponse:
        active_session_id = session_id or str(uuid4())
        history = self.memory.get_history(active_session_id)
        pending_booking = self.memory.get_pending_booking(active_session_id)

        if is_booking_cancellation(message):
            if pending_booking is not None:
                self.memory.clear_pending_booking(active_session_id)
                answer = (
                    "Understood. I cancelled the pending interview request "
                    "and did not save a booking."
                )
                booking_status = "cancelled"
            else:
                answer = "There is no pending interview request in this chat session to cancel."
                booking_status = "none"
            self.memory.append_turn(active_session_id, message, answer)
            return ChatResponse(
                session_id=active_session_id,
                answer=answer,
                booking_status=booking_status,
            )

        if pending_booking is not None or is_booking_request(message):
            answer, booking_status, booking_id, missing = self._handle_booking(
                db, active_session_id, message, history, pending_booking or {}
            )
            self.memory.append_turn(active_session_id, message, answer)
            return ChatResponse(
                session_id=active_session_id,
                answer=answer,
                sources=[],
                booking_status=booking_status,
                booking_id=booking_id,
                missing_booking_fields=missing,
            )

        query_vector = self.embeddings.embed_query(message)
        points = self.vector_store.search(query_vector, top_k or self.settings.default_top_k)
        context_parts: list[str] = []
        sources: list[SourceItem] = []

        for point in points:
            payload = point.payload or {}
            text = str(payload.get("text", ""))
            if not text:
                continue
            source_number = len(sources) + 1
            context_parts.append(f"[{source_number}] {text}")
            sources.append(
                SourceItem(
                    document_id=str(payload.get("document_id", "")),
                    filename=str(payload.get("filename", "Unknown document")),
                    chunk_index=int(payload.get("chunk_index", 0)),
                    score=float(point.score or 0.0),
                    text_excerpt=text[:350],
                )
            )

        answer = self.llm.generate_answer(message, history, "\n\n".join(context_parts))
        self.memory.append_turn(active_session_id, message, answer)
        return ChatResponse(session_id=active_session_id, answer=answer, sources=sources)

    def _handle_booking(
        self,
        db: Session,
        session_id: str,
        message: str,
        history: list[dict[str, str]],
        existing: dict[str, str | None],
    ) -> tuple[str, str, str | None, list[str]]:
        today = datetime.now(ZoneInfo(self.settings.timezone)).date()
        extracted = self.llm.extract_booking_fields(message, history, existing, today)
        merged, missing, invalid = merge_and_validate_booking(existing, extracted, self.settings)

        if missing:
            self.memory.save_pending_booking(session_id, merged)
            return build_missing_fields_prompt(missing, invalid), "collecting", None, missing

        booking = create_booking(db, session_id, merged, self.settings)
        self.memory.clear_pending_booking(session_id)
        answer = (
            f"Your interview request has been saved. Reference ID: {booking.id}. "
            f"Requested for {booking.interview_date.isoformat()} at "
            f"{booking.interview_time.strftime('%H:%M')} ({booking.timezone_name}). "
            "The request is pending; the hiring team still needs to confirm availability."
        )
        return answer, "requested", booking.id, []
