from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_embedder, get_graph_client, get_qdrant
from app.schemas import SyncPageRequest, SyncRequest
from app.services.embeddings import EmbeddingService
from app.services.graph_onenote import GraphOneNoteClient
from app.services.qdrant_store import QdrantStore
from app.services.sync_manager import SyncManager

router = APIRouter(prefix='/sync', tags=['sync'])


def _manager(db: Session, graph: GraphOneNoteClient, embedder: EmbeddingService, qdrant: QdrantStore) -> SyncManager:
    return SyncManager(db=db, graph=graph, embedder=embedder, qdrant=qdrant)


@router.post('')
async def run_sync(
    payload: SyncRequest,
    db: Session = Depends(get_db),
    graph: GraphOneNoteClient = Depends(get_graph_client),
    embedder: EmbeddingService = Depends(get_embedder),
    qdrant: QdrantStore = Depends(get_qdrant),
):
    m = _manager(db, graph, embedder, qdrant)
    run = await m.sync(mode=payload.mode, dry_run=payload.dry_run, max_pages=payload.max_pages)
    return {
        'run_id': run.id,
        'status': run.status,
        'pages_processed': run.pages_processed,
        'chunks_upserted': run.chunks_upserted,
        'error': run.error,
    }


@router.post('/page/{page_id}')
async def run_sync_page(
    page_id: str,
    payload: SyncPageRequest,
    db: Session = Depends(get_db),
    graph: GraphOneNoteClient = Depends(get_graph_client),
    embedder: EmbeddingService = Depends(get_embedder),
    qdrant: QdrantStore = Depends(get_qdrant),
):
    m = _manager(db, graph, embedder, qdrant)
    await m.sync_page(page_id=page_id, dry_run=payload.dry_run, with_ocr=payload.with_ocr)
    return {'ok': True, 'page_id': page_id}
