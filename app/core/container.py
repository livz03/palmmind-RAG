from dataclasses import dataclass

from app.core.config import Settings
from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMService
from app.services.memory_service import RedisChatMemory
from app.services.rag_service import RAGService
from app.services.vector_store import QdrantVectorStore


@dataclass(slots=True)
class ServiceContainer:
    settings: Settings
    embeddings: EmbeddingService
    vector_store: QdrantVectorStore
    llm: LLMService
    memory: RedisChatMemory
    rag: RAGService


def build_container(settings: Settings) -> ServiceContainer:
    embeddings = EmbeddingService(settings)
    vector_store = QdrantVectorStore(settings)
    llm = LLMService(settings)
    memory = RedisChatMemory(settings)
    rag = RAGService(settings, embeddings, vector_store, llm, memory)
    return ServiceContainer(
        settings=settings,
        embeddings=embeddings,
        vector_store=vector_store,
        llm=llm,
        memory=memory,
        rag=rag,
    )
