from fastapi import FastAPI

from app.api.routes.search import router as search_router
from app.api.routes.settings import router as settings_router
from app.api.routes.status import router as status_router
from app.api.routes.sync import router as sync_router
from app.core.logging import setup_logging
from app.core.scheduler import SyncScheduler
from app.db.models import Base
from app.db.session import engine

setup_logging()
app = FastAPI(title='openClawOneNote Backend', version='0.1.0')

app.include_router(status_router)
app.include_router(settings_router)
app.include_router(sync_router)
app.include_router(search_router)

scheduler = SyncScheduler()


@app.on_event('startup')
async def on_startup():
    Base.metadata.create_all(bind=engine)
    scheduler.start()


@app.on_event('shutdown')
async def on_shutdown():
    await scheduler.stop()
