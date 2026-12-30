from collections.abc import Iterable

from fastembed import TextEmbedding

from app.core.config import Settings


class EmbeddingService:
    """Local CPU embedding service backed by FastEmbed/ONNX Runtime."""

    def __init__(self, settings: Settings) -> None:
        self._model = TextEmbedding(model_name=settings.embedding_model)
        self.dimension = settings.embedding_dimension

    def embed_documents(self, texts: Iterable[str]) -> list[list[float]]:
        vectors = [vector.tolist() for vector in self._model.embed(list(texts))]
        if any(len(vector) != self.dimension for vector in vectors):
            raise ValueError(
                "Embedding dimension mismatch. Check EMBEDDING_MODEL and EMBEDDING_DIMENSION."
            )
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]
