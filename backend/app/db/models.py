from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


def utcnow():
    return datetime.now(timezone.utc)


class SettingsModel(Base):
    __tablename__ = 'settings'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    auto_sync_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    ocr_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sync_interval_minutes: Mapped[int] = mapped_column(Integer, default=30)
    sync_max_pages_per_run: Mapped[int] = mapped_column(Integer, default=10)


class PageState(Base):
    __tablename__ = 'pages_state'

    page_id: Mapped[str] = mapped_column(String, primary_key=True)
    last_modified: Mapped[str] = mapped_column(String, default='')
    content_hash: Mapped[str] = mapped_column(String, default='')
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ResourceCache(Base):
    __tablename__ = 'resources_cache'

    sha256: Mapped[str] = mapped_column(String, primary_key=True)
    mime_type: Mapped[str] = mapped_column(String, default='')
    byte_size: Mapped[int] = mapped_column(Integer, default=0)
    ocr_text: Mapped[str] = mapped_column(Text, default='')
    status: Mapped[str] = mapped_column(String, default='PENDING')
    error: Mapped[str] = mapped_column(Text, default='')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SyncRun(Base):
    __tablename__ = 'sync_runs'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_type: Mapped[str] = mapped_column(String)
    page_id: Mapped[str] = mapped_column(String, default='')
    dry_run: Mapped[bool] = mapped_column(Boolean, default=False)
    with_ocr: Mapped[bool] = mapped_column(Boolean, default=True)
    pages_processed: Mapped[int] = mapped_column(Integer, default=0)
    chunks_upserted: Mapped[int] = mapped_column(Integer, default=0)
    embeddings_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String, default='RUNNING')
    error: Mapped[str] = mapped_column(Text, default='')
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
