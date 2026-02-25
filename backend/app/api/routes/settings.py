from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models import SettingsModel
from app.schemas import SettingsResponse, SettingsUpdate

router = APIRouter(prefix='/settings', tags=['settings'])


def _get_or_create(db: Session) -> SettingsModel:
    row = db.get(SettingsModel, 1)
    if row:
        return row
    row = SettingsModel(id=1)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.get('', response_model=SettingsResponse)
def get_settings(db: Session = Depends(get_db)):
    row = _get_or_create(db)
    return SettingsResponse(
        auto_sync_enabled=row.auto_sync_enabled,
        ocr_enabled=row.ocr_enabled,
        sync_interval_minutes=row.sync_interval_minutes,
        sync_max_pages_per_run=row.sync_max_pages_per_run,
    )


@router.put('', response_model=SettingsResponse)
def update_settings(payload: SettingsUpdate, db: Session = Depends(get_db)):
    row = _get_or_create(db)
    if payload.auto_sync_enabled is not None:
        row.auto_sync_enabled = payload.auto_sync_enabled
    if payload.ocr_enabled is not None:
        row.ocr_enabled = payload.ocr_enabled
    if payload.sync_interval_minutes is not None:
        row.sync_interval_minutes = payload.sync_interval_minutes
    if payload.sync_max_pages_per_run is not None:
        row.sync_max_pages_per_run = payload.sync_max_pages_per_run

    db.add(row)
    db.commit()
    db.refresh(row)

    return SettingsResponse(
        auto_sync_enabled=row.auto_sync_enabled,
        ocr_enabled=row.ocr_enabled,
        sync_interval_minutes=row.sync_interval_minutes,
        sync_max_pages_per_run=row.sync_max_pages_per_run,
    )
