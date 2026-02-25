from fastapi import APIRouter, Depends

from app.api.deps import get_embedder, get_qdrant
from app.schemas import SearchRequest, SearchResult
from app.services.embeddings import EmbeddingService
from app.services.qdrant_store import QdrantStore

router = APIRouter(prefix='/search', tags=['search'])


@router.post('', response_model=list[SearchResult])
def search(
    payload: SearchRequest,
    embedder: EmbeddingService = Depends(get_embedder),
    qdrant: QdrantStore = Depends(get_qdrant),
):
    vector = embedder.embed_texts([payload.q])[0]
    filters = {'deleted': payload.filters.deleted if payload.filters else False}
    if payload.filters and payload.filters.notebook:
        filters['notebook'] = payload.filters.notebook
    if payload.filters and payload.filters.section:
        filters['section'] = payload.filters.section

    points = qdrant.search(vector=vector, top_k=payload.top_k, filters=filters)
    resp: list[SearchResult] = []
    for p in points:
        pl = p.payload or {}
        resp.append(
            SearchResult(
                page_title=pl.get('page_title', ''),
                snippet=(pl.get('text', '')[:220] + '...') if len(pl.get('text', '')) > 220 else pl.get('text', ''),
                score=float(p.score),
                content_url=pl.get('content_url'),
                last_modified=pl.get('last_modified'),
                notebook=pl.get('notebook'),
                section=pl.get('section'),
            )
        )
    return resp
