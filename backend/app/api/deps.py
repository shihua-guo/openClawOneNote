from functools import lru_cache

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.services.embeddings import EmbeddingService
from app.services.graph_auth import GraphAuth
from app.services.graph_onenote import GraphOneNoteClient
from app.services.qdrant_store import QdrantStore


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@lru_cache
def get_graph_auth() -> GraphAuth:
    return GraphAuth()


@lru_cache
def get_graph_client() -> GraphOneNoteClient:
    return GraphOneNoteClient(get_graph_auth())


@lru_cache
def get_embedder() -> EmbeddingService:
    return EmbeddingService()


@lru_cache
def get_qdrant() -> QdrantStore:
    q = QdrantStore()
    q.ensure_collection()
    return q
