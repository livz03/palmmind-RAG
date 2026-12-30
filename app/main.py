from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.api.routes.chat import router as chat_router
from app.api.routes.documents import router as documents_router
from app.core.config import get_settings
from app.core.container import build_container
from app.db.base import Base
from app.db.session import engine
from app.db import models  # noqa: F401 - registers ORM models with Base.metadata

settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)


@asynccontextmanager
async def lifespan(application: FastAPI):
    Base.metadata.create_all(bind=engine)
    services = build_container(settings)
    services.memory.health_check()
    services.vector_store.health_check()
    application.state.services = services
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Document ingestion and conversational RAG backend with Qdrant, Redis, SQL metadata, "
        "and LLM-assisted interview request collection."
    ),
    lifespan=lifespan,
)
app.include_router(documents_router, prefix=settings.api_v1_prefix)
app.include_router(chat_router, prefix=settings.api_v1_prefix)


@app.get("/health", tags=["Operations"])
def health() -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content={"status": "ok", "environment": settings.app_env},
    )
