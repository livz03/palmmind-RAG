import time
from uuid import uuid4

from qdrant_client import QdrantClient, models

from app.core.config import Settings


class QdrantVectorStore:
    def __init__(self, settings: Settings) -> None:
        self.collection_name = settings.qdrant_collection
        self.client = QdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key,
        )
        self._ensure_collection(settings.embedding_dimension)

    def _ensure_collection(self, dimension: int) -> None:
        last_error: Exception | None = None

        for attempt in range(15):
            try:
                if not self.client.collection_exists(self.collection_name):
                    self.client.create_collection(
                        collection_name=self.collection_name,
                        vectors_config=models.VectorParams(
                            size=dimension,
                            distance=models.Distance.COSINE,
                        ),
                    )
                return

            except Exception as exc:
                last_error = exc

                if attempt == 14:
                    break

                time.sleep(2)

        raise RuntimeError(
            "Qdrant did not become ready during application startup."
        ) from last_error

    def upsert_document_chunks(
        self,
        document_id: str,
        filename: str,
        chunks: list[str],
        vectors: list[list[float]],
    ) -> list[str]:
        if len(chunks) != len(vectors):
            raise ValueError("Each chunk must have exactly one embedding vector.")

        vector_ids = [str(uuid4()) for _ in chunks]

        points = [
            models.PointStruct(
                id=vector_id,
                vector=vector,
                payload={
                    "document_id": document_id,
                    "filename": filename,
                    "chunk_index": index,
                    "text": chunk,
                },
            )
            for index, (vector_id, chunk, vector) in enumerate(
                zip(vector_ids, chunks, vectors, strict=True)
            )
        ]

        if points:
            self.client.upsert(
                collection_name=self.collection_name,
                points=points,
                wait=True,
            )

        return vector_ids

    def search(
        self,
        query_vector: list[float],
        limit: int,
    ) -> list[models.ScoredPoint]:
        response = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            limit=limit,
            with_payload=True,
        )
        return response.points

    def delete_document(self, document_id: str) -> None:
        self.client.delete(
            collection_name=self.collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="document_id",
                            match=models.MatchValue(value=document_id),
                        )
                    ]
                )
            ),
            wait=True,
        )

    def health_check(self) -> bool:
        return self.client.collection_exists(self.collection_name)
