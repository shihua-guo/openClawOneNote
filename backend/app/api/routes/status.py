from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models import SyncRun

router = APIRouter(tags=['status'])


@router.get('/health')
def health():
    return {'ok': True}


@router.get('/sync/status')
def sync_status(db: Session = Depends(get_db)):
    rows = db.execute(select(SyncRun).order_by(SyncRun.id.desc()).limit(10)).scalars().all()
    return [
        {
            'id': r.id,
            'run_type': r.run_type,
            'status': r.status,
            'page_id': r.page_id,
            'pages_processed': r.pages_processed,
            'chunks_upserted': r.chunks_upserted,
            'embeddings_count': r.embeddings_count,
            'error': r.error,
            'started_at': r.started_at,
            'finished_at': r.finished_at,
        }
        for r in rows
    ]
