# openClawOneNote

Backend implementation based on `design.md`.

## Implemented (phase-1 backend)

- FastAPI service with endpoints:
  - `POST /search`
  - `POST /sync`
  - `POST /sync/page/{page_id}`
  - `GET /settings`
  - `PUT /settings`
  - `GET /health`
  - `GET /sync/status`
- Microsoft Graph OneNote client (device code auth via MSAL)
- Incremental/full sync manager
- HTML parsing + chunking
- OpenAI-compatible embeddings client (`/v1/embeddings`)
- Qdrant upsert/search integration
- SQLite state store (`settings`, `pages_state`, `sync_runs`, `resources_cache` tables)
- Auto sync scheduler controlled by `auto_sync_enabled`

## Not implemented yet

- OCR worker execution pipeline (table is prepared, worker placeholder to be added next)
- Frontend (intentionally skipped per request)

## Quick start

```bash
cd backend
cp .env.example .env
# fill GRAPH_CLIENT_ID and embedding/qdrant settings
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Or use Docker Compose at repo root.
