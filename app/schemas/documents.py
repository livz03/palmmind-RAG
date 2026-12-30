from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ChunkingStrategy = Literal["fixed_size", "recursive"]


class DocumentIngestResponse(BaseModel):
    document_id: str
    filename: str
    chunking_strategy: ChunkingStrategy
    chunks_created: int
    message: str


class DocumentMetadataResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    content_type: str
    file_size_bytes: int
    chunking_strategy: str
    chunk_count: int
    created_at: datetime
