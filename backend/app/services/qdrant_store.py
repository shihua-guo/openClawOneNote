from __future__ import annotations

from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.http import models

from app.core.config import settings


class QdrantStore:
    def __init__(self) -> None:
        self.client = QdrantClient(url=settings.qdrant_url)
        self.collection = settings.qdrant_collection

    def ensure_collection(self):
        collections = [c.name for c in self.client.get_collections().collections]
        if self.collection in collections:
            return
        self.client.create_collection(
            collection_name=self.collection,
            vectors_config=models.VectorParams(
                size=settings.qdrant_vector_size,
                distance=models.Distance.COSINE,
            ),
        )

    def upsert_points(self, points: list[models.PointStruct]):
        if not points:
            return
        self.client.upsert(collection_name=self.collection, points=points, wait=True)

    def search(self, vector: list[float], top_k: int, filters: dict[str, Any] | None = None):
        must = []
        if filters:
            for key, value in filters.items():
                must.append(models.FieldCondition(key=key, match=models.MatchValue(value=value)))

        query_filter = models.Filter(must=must) if must else None
        return self.client.search(
            collection_name=self.collection,
            query_vector=vector,
            limit=top_k,
            query_filter=query_filter,
            with_payload=True,
        )

    def mark_page_deleted(self, page_id: str):
        self.client.set_payload(
            collection_name=self.collection,
            payload={"deleted": True},
            points=models.FilterSelector(
                filter=models.Filter(
                    must=[models.FieldCondition(key='page_id', match=models.MatchValue(value=page_id))]
                )
            ),
        )
