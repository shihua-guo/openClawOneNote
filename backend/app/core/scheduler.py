import asyncio
import logging

from sqlalchemy.orm import Session

from app.api.deps import get_embedder, get_graph_client, get_qdrant
from app.db.models import SettingsModel
from app.db.session import SessionLocal
from app.services.sync_manager import SyncManager

logger = logging.getLogger(__name__)


class SyncScheduler:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._stopped = False

    def start(self):
        if self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self):
        self._stopped = True
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _loop(self):
        while not self._stopped:
            db: Session = SessionLocal()
            try:
                settings = db.get(SettingsModel, 1)
                if settings and settings.auto_sync_enabled:
                    logger.info('auto sync triggered')
                    mgr = SyncManager(db=db, graph=get_graph_client(), embedder=get_embedder(), qdrant=get_qdrant())
                    await mgr.sync(mode='incremental', dry_run=False, max_pages=settings.sync_max_pages_per_run)

                sleep_min = settings.sync_interval_minutes if settings else 30
                await asyncio.sleep(max(1, sleep_min) * 60)
            except Exception as e:
                logger.exception('scheduler loop error: %s', e)
                await asyncio.sleep(60)
            finally:
                db.close()
