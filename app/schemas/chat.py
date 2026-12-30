from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    session_id: str | None = Field(default=None, min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=10_000)
    top_k: int | None = Field(default=None, ge=1, le=20)


class SourceItem(BaseModel):
    document_id: str
    filename: str
    chunk_index: int
    score: float
    text_excerpt: str


class ChatResponse(BaseModel):
    session_id: str
    answer: str
    sources: list[SourceItem] = Field(default_factory=list)
    booking_status: str | None = None
    booking_id: str | None = None
    missing_booking_fields: list[str] = Field(default_factory=list)
