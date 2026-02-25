from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from qdrant_client.http import models as qmodels
from sqlalchemy.orm import Session

from app.db.models import PageState, SettingsModel, SyncRun
from app.services.chunking import split_text
from app.services.embeddings import EmbeddingService
from app.services.graph_onenote import GraphOneNoteClient
from app.services.parse_onenote import html_to_text_and_title
from app.services.qdrant_store import QdrantStore
from app.utils.hashing import sha256_text, stable_point_id


class SyncManager:
    def __init__(self, db: Session, graph: GraphOneNoteClient, embedder: EmbeddingService, qdrant: QdrantStore):
        self.db = db
        self.graph = graph
        self.embedder = embedder
        self.qdrant = qdrant

    def _get_or_init_settings(self) -> SettingsModel:
        row = self.db.get(SettingsModel, 1)
        if row:
            return row
        row = SettingsModel(id=1)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def _start_run(self, run_type: str, page_id: str = '', dry_run: bool = False, with_ocr: bool = True) -> SyncRun:
        run = SyncRun(run_type=run_type, page_id=page_id, dry_run=dry_run, with_ocr=with_ocr, status='RUNNING')
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)
        return run

    def _finish_run(self, run: SyncRun, status: str = 'SUCCESS', error: str = ''):
        run.status = status
        run.error = error
        run.finished_at = datetime.now(timezone.utc)
        self.db.add(run)
        self.db.commit()

    async def sync_page(self, page_id: str, dry_run: bool = False, with_ocr: bool = True):
        run = self._start_run('single_page', page_id=page_id, dry_run=dry_run, with_ocr=with_ocr)
        try:
            page_meta = await self.graph.get_page_meta(page_id)
            await self._sync_page_from_meta(page_meta, dry_run=dry_run)
            run.pages_processed = 1
            self.db.add(run)
            self.db.commit()
            self._finish_run(run)
        except Exception as e:
            self._finish_run(run, status='FAILED', error=str(e))
            raise

    async def sync(self, mode: Literal['incremental', 'full'] = 'incremental', dry_run: bool = False, max_pages: int | None = None):
        settings = self._get_or_init_settings()
        run = self._start_run(mode, dry_run=dry_run, with_ocr=settings.ocr_enabled)
        processed = 0
        chunks_total = 0

        try:
            effective_max = max_pages or settings.sync_max_pages_per_run
            notebooks = await self.graph.list_notebooks()
            seen_page_ids: set[str] = set()

            for nb in notebooks:
                sections = await self.graph.list_sections(nb['id'])
                for sec in sections:
                    async for page in self.graph.iter_pages_by_section(sec['id']):
                        seen_page_ids.add(page['id'])
                        state = self.db.get(PageState, page['id'])
                        if mode == 'incremental' and state and state.last_modified == page.get('lastModifiedDateTime'):
                            continue

                        chunks = await self._sync_page_from_meta(page, dry_run=dry_run, notebook=nb.get('displayName'), section=sec.get('displayName'))
                        processed += 1
                        chunks_total += chunks

                        if effective_max and processed >= effective_max:
                            break
                    if effective_max and processed >= effective_max:
                        break
                if effective_max and processed >= effective_max:
                    break

            # soft delete detect (incremental only)
            if mode == 'incremental':
                rows = self.db.query(PageState).all()
                for row in rows:
                    if row.page_id not in seen_page_ids and not row.deleted:
                        row.deleted = True
                        self.qdrant.mark_page_deleted(row.page_id)
                        self.db.add(row)
                self.db.commit()

            run.pages_processed = processed
            run.chunks_upserted = chunks_total
            run.embeddings_count = chunks_total
            self.db.add(run)
            self.db.commit()
            self._finish_run(run)
            return run
        except Exception as e:
            self._finish_run(run, status='FAILED', error=str(e))
            raise

    async def _sync_page_from_meta(self, page_meta: dict, dry_run: bool = False, notebook: str | None = None, section: str | None = None) -> int:
        page_id = page_meta['id']
        last_modified = page_meta.get('lastModifiedDateTime', '')

        html = await self.graph.get_page_content(page_id)
        content_hash = sha256_text(html)
        text, parsed_title = html_to_text_and_title(html)
        title = page_meta.get('title') or parsed_title

        chunks = split_text(text)
        if dry_run:
            return len(chunks)

        vectors = self.embedder.embed_texts([c.text for c in chunks])
        points: list[qmodels.PointStruct] = []
        for c, vec in zip(chunks, vectors):
            points.append(
                qmodels.PointStruct(
                    id=stable_point_id(page_id, c.chunk_index),
                    vector=vec,
                    payload={
                        'source': 'onenote',
                        'page_id': page_id,
                        'page_title': title,
                        'notebook': notebook or '',
                        'section': section or '',
                        'chunk_index': c.chunk_index,
                        'text': c.text,
                        'content_url': page_meta.get('contentUrl', ''),
                        'last_modified': last_modified,
                        'deleted': False,
                        'has_ocr': False,
                    },
                )
            )

        self.qdrant.upsert_points(points)

        state = self.db.get(PageState, page_id) or PageState(page_id=page_id)
        state.last_modified = last_modified
        state.content_hash = content_hash
        state.deleted = False
        state.updated_at = datetime.now(timezone.utc)
        self.db.add(state)
        self.db.commit()
        return len(chunks)
