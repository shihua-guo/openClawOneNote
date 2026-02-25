from __future__ import annotations

from typing import Any

import httpx

from app.services.graph_auth import GraphAuth


class GraphOneNoteClient:
    def __init__(self, auth: GraphAuth) -> None:
        self.auth = auth
        self.base_url = 'https://graph.microsoft.com/v1.0'

    async def _get(self, path_or_url: str) -> dict[str, Any]:
        token = self.auth.get_access_token()
        url = path_or_url if path_or_url.startswith('http') else f'{self.base_url}{path_or_url}'
        headers = {'Authorization': f'Bearer {token}'}
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.get(url, headers=headers)
            r.raise_for_status()
            return r.json()

    async def _get_text(self, path_or_url: str) -> str:
        token = self.auth.get_access_token()
        url = path_or_url if path_or_url.startswith('http') else f'{self.base_url}{path_or_url}'
        headers = {'Authorization': f'Bearer {token}'}
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.get(url, headers=headers)
            r.raise_for_status()
            return r.text

    async def list_notebooks(self) -> list[dict[str, Any]]:
        data = await self._get('/me/onenote/notebooks?$select=id,displayName')
        return data.get('value', [])

    async def list_sections(self, notebook_id: str) -> list[dict[str, Any]]:
        data = await self._get(f'/me/onenote/notebooks/{notebook_id}/sections?$select=id,displayName')
        return data.get('value', [])

    async def iter_pages_by_section(self, section_id: str):
        url = f'/me/onenote/sections/{section_id}/pages?$select=id,title,lastModifiedDateTime,contentUrl'
        while url:
            data = await self._get(url)
            for page in data.get('value', []):
                yield page
            url = data.get('@odata.nextLink')

    async def get_page_content(self, page_id: str) -> str:
        return await self._get_text(f'/me/onenote/pages/{page_id}/content')

    async def get_page_meta(self, page_id: str) -> dict[str, Any]:
        return await self._get(f'/me/onenote/pages/{page_id}?$select=id,title,lastModifiedDateTime,contentUrl')
