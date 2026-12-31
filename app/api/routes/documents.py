import hashlib
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pypdf.errors import PdfReadError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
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
    max_size = services.settings.max_upload_size_mb * 1024 * 1024
    content = file.file.read(max_size + 1)

    if len(content) > max_size:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Uploaded file exceeds the configured size limit.",
        )

    content_hash = hashlib.sha256(content).hexdigest()

    existing_document = db.scalar(select(Document).where(Document.content_hash == content_hash))

    if existing_document:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This exact document has already been uploaded.",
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
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if not chunks:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The document did not produce any text chunks.",
        )

    document = Document(
        filename=filename,
        content_type=content_type,
        file_size_bytes=len(content),
        content_hash=content_hash,
        chunking_strategy=strategy,
        chunk_count=len(chunks),
    )

    vector_ids: list[str] = []

    try:
        db.add(document)
        db.flush()

        vectors = services.embeddings.embed_documents(chunks)

        vector_ids = services.vector_store.upsert_document_chunks(
            document.id,
            filename,
            chunks,
            vectors,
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

    except IntegrityError as exc:
        db.rollback()

        # Check whether another request inserted this exact document.
        duplicate_id = db.scalar(select(Document.id).where(Document.content_hash == content_hash))

        if duplicate_id is not None:
            logger.warning("Duplicate document upload detected for %s", filename)

            if vector_ids:
                try:
                    services.vector_store.delete_document(document.id)
                except Exception:
                    logger.exception(
                        "Failed to clean up Qdrant vectors for document %s",
                        document.id,
                    )

            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This exact document has already been uploaded.",
            ) from exc

        logger.exception("Database integrity error during ingestion of %s", filename)

        if vector_ids:
            try:
                services.vector_store.delete_document(document.id)
            except Exception:
                logger.exception(
                    "Failed to clean up Qdrant vectors for document %s",
                    document.id,
                )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Document ingestion failed. Check service logs.",
        ) from exc

    except Exception as exc:
        logger.exception("Document ingestion failed for %s", filename)
        db.rollback()

        if vector_ids:
            try:
                services.vector_store.delete_document(document.id)
            except Exception:
                logger.exception(
                    "Failed to clean up Qdrant vectors for document %s",
                    document.id,
                )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Document ingestion failed. Check service logs.",
        ) from exc

    return DocumentIngestResponse(
        document_id=document.id,
        filename=filename,
        chunking_strategy=strategy,
        chunks_created=len(chunks),
        message="Document extracted, chunked, embedded, and indexed successfully.",
    )
