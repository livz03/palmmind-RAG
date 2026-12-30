import logging
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pypdf.errors import PdfReadError
from sqlalchemy.orm import Session

from app.api.dependencies import get_services
from app.core.container import ServiceContainer
from app.db.models import Document, DocumentChunk
from app.db.session import get_db
from app.schemas.documents import ChunkingStrategy, DocumentIngestResponse
from app.services.chunking import chunk_text
from app.services.document_processor import (
    EmptyDocumentError,
    UnsupportedDocumentError,
    extract_text,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["Documents"])


@router.post(
    "",
    response_model=DocumentIngestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and ingest a PDF or TXT document",
)
def ingest_document(
    file: UploadFile = File(...),
    strategy: ChunkingStrategy = Query(default="recursive"),
    db: Session = Depends(get_db),
    services: ServiceContainer = Depends(get_services),
) -> DocumentIngestResponse:
    filename = Path(file.filename or "uploaded-file").name
    content = file.file.read(services.settings.max_upload_size_mb * 1024 * 1024 + 1)
    if len(content) > services.settings.max_upload_size_mb * 1024 * 1024:
        raise HTTPException(
            status_code=413, detail="Uploaded file exceeds the configured size limit."
        )

    try:
        text, content_type = extract_text(filename, content)
        chunks = chunk_text(
            text,
            strategy,
            services.settings.chunk_size,
            services.settings.chunk_overlap,
        )
    except (
        UnsupportedDocumentError,
        EmptyDocumentError,
        PdfReadError,
        UnicodeError,
        ValueError,
    ) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not chunks:
        raise HTTPException(status_code=400, detail="The document did not produce any text chunks.")

    document = Document(
        filename=filename,
        content_type=content_type,
        file_size_bytes=len(content),
        chunking_strategy=strategy,
        chunk_count=len(chunks),
    )
    vector_ids: list[str] = []
    try:
        db.add(document)
        db.flush()  # Generate the document UUID before sending points to Qdrant.
        vectors = services.embeddings.embed_documents(chunks)
        vector_ids = services.vector_store.upsert_document_chunks(
            document.id, filename, chunks, vectors
        )
        db.add_all(
            [
                DocumentChunk(
                    document_id=document.id,
                    chunk_index=index,
                    text=chunk,
                    vector_id=vector_ids[index],
                )
                for index, chunk in enumerate(chunks)
            ]
        )
        db.commit()
    except Exception as exc:
        logger.exception("Document ingestion failed for %s", filename)
        db.rollback()
        if vector_ids:
            try:
                services.vector_store.delete_document(document.id)
            except Exception:
                # The original exception is more useful; a reconciliation job can clean orphans.
                pass
        raise HTTPException(
            status_code=500, detail="Document ingestion failed. Check service logs."
        ) from exc

    return DocumentIngestResponse(
        document_id=document.id,
        filename=filename,
        chunking_strategy=strategy,
        chunks_created=len(chunks),
        message="Document extracted, chunked, embedded, and indexed successfully.",
    )
