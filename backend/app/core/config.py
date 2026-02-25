from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', env_file_encoding='utf-8', extra='ignore')

    app_host: str = '0.0.0.0'
    app_port: int = 8000
    log_level: str = 'INFO'

    graph_client_id: str = ''
    graph_tenant: str = 'consumers'
    graph_scopes: str = 'Notes.Read offline_access'
    token_cache_path: str = '/data/msal_token_cache.bin'

    sqlite_path: str = '/data/app.db'

    qdrant_url: str = 'http://localhost:6333'
    qdrant_collection: str = 'onenote_chunks'
    qdrant_vector_size: int = 1024

    embeddings_base_url: str = 'http://localhost:8001/v1'
    embeddings_model: str = 'qwen-embedding'
    embeddings_api_key: str = 'EMPTY'

    auto_sync_enabled: bool = False
    ocr_enabled: bool = True
    sync_interval_minutes: int = 30
    sync_max_pages_per_run: int = 10
    sync_concurrency: int = 2


settings = Settings()
