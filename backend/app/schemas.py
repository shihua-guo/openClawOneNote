from pydantic import BaseModel, Field


class SearchFilters(BaseModel):
    notebook: str | None = None
    section: str | None = None
    deleted: bool = False


class SearchRequest(BaseModel):
    q: str = Field(min_length=1)
    top_k: int = Field(default=20, ge=1, le=100)
    filters: SearchFilters | None = None


class SearchResult(BaseModel):
    page_title: str
    snippet: str
    score: float
    content_url: str | None = None
    last_modified: str | None = None
    notebook: str | None = None
    section: str | None = None


class SyncRequest(BaseModel):
    mode: str = Field(default='incremental', pattern='^(incremental|full)$')
    dry_run: bool = False
    max_pages: int | None = Field(default=None, ge=1)


class SyncPageRequest(BaseModel):
    dry_run: bool = False
    with_ocr: bool = True


class SettingsResponse(BaseModel):
    auto_sync_enabled: bool
    ocr_enabled: bool
    sync_interval_minutes: int
    sync_max_pages_per_run: int


class SettingsUpdate(BaseModel):
    auto_sync_enabled: bool | None = None
    ocr_enabled: bool | None = None
    sync_interval_minutes: int | None = Field(default=None, ge=1)
    sync_max_pages_per_run: int | None = Field(default=None, ge=1)
