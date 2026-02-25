import json
import os
from pathlib import Path

import msal

from app.core.config import settings


class GraphAuth:
    def __init__(self) -> None:
        self.cache_path = Path(settings.token_cache_path)
        self.cache = msal.SerializableTokenCache()
        if self.cache_path.exists():
            self.cache.deserialize(self.cache_path.read_text(encoding='utf-8'))

        authority = f"https://login.microsoftonline.com/{settings.graph_tenant}"
        self.app = msal.PublicClientApplication(
            client_id=settings.graph_client_id,
            authority=authority,
            token_cache=self.cache,
        )

    def _persist_cache(self):
        if self.cache.has_state_changed:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(self.cache.serialize(), encoding='utf-8')

    def get_access_token(self) -> str:
        scopes = settings.graph_scopes.split()
        accounts = self.app.get_accounts()
        if accounts:
            result = self.app.acquire_token_silent(scopes, account=accounts[0])
            if result and 'access_token' in result:
                self._persist_cache()
                return result['access_token']

        flow = self.app.initiate_device_flow(scopes=scopes)
        if 'user_code' not in flow:
            raise RuntimeError(f'Failed to create device flow: {json.dumps(flow)}')

        print('\n=== Microsoft Device Login Required ===')
        print(flow.get('message', 'Open browser and finish device code login.'))
        result = self.app.acquire_token_by_device_flow(flow)
        if 'access_token' not in result:
            raise RuntimeError(f'Graph auth failed: {result}')

        self._persist_cache()
        return result['access_token']
