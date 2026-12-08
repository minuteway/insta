"""Unified Login (Facebook Login for Business). Reads only assigned accounts."""
import contextlib
import time
from urllib.parse import urlencode

import httpx

from ..tokens import TokenStore
from .base import MEDIA_FIELDS, PROFILE_FIELDS, Provider, graph_get, normalize_profile
from .errors import (
    AccountNotAssigned,
    AuthRequired,
    NotConfigured,
    OAuthFailed,
    UpstreamError,
)


class UnifiedLoginProvider(Provider):
    name = "unified_login"
    source = "unified_login"
    source_label = "Instagram API (Unified Login)"
    supports_oauth = True

    def __init__(self, settings):
        super().__init__(settings)
        self.store = TokenStore(settings.data_dir / "unified_login.db")

    @property
    def oauth_configured(self) -> bool:
        s = self.settings
        return bool(s.unified_app_id and s.unified_app_secret and s.unified_config_id)

    def _token(self) -> str | None:
        if self.settings.unified_token:
            return self.settings.unified_token
        stored = self.store.load()
        return stored["access_token"] if stored else None

    @property
    def configured(self) -> bool:
        return bool(self.settings.unified_token) or self.oauth_configured

    @property
    def connected(self) -> bool:
        return self._token() is not None

    def token_status(self) -> str:
        if not self._token():
            return "missing"
        stored = None if self.settings.unified_token else self.store.load()
        if stored and stored["expires_at"] and stored["expires_at"] < time.time():
            return "expired"
        return "valid"

    def start_url(self, state: str) -> str:
        s = self.settings
        if not self.oauth_configured:
            raise NotConfigured()
        query = urlencode({
            "client_id": s.unified_app_id,
            "redirect_uri": s.unified_redirect,
            "response_type": "code",
            "config_id": s.unified_config_id,
            "state": state,
        })
        return f"https://www.facebook.com/{s.unified_version}/dialog/oauth?{query}"

    async def exchange(self, code: str) -> str | None:
        s = self.settings
        url = f"{s.unified_base}/{s.unified_version}/oauth/access_token"
        params = {
            "client_id": s.unified_app_id,
            "client_secret": s.unified_app_secret,
            "redirect_uri": s.unified_redirect,
            "code": code,
        }
        try:
            async with self.client() as client:
                resp = await client.get(url, params=params)
            body = resp.json()
        except (httpx.HTTPError, ValueError):
            raise OAuthFailed() from None
        token = body.get("access_token") if isinstance(body, dict) else None
        if resp.status_code >= 400 or not token:
            raise OAuthFailed()
        username = None
        with contextlib.suppress(Exception):
            accounts = await self._assigned(token)
            username = accounts[0]["username"] if accounts else None
        self.store.save(token, username=username, expires_in=body.get("expires_in"))
        return username

    def disconnect(self) -> None:
        self.store.clear()

    async def _assigned(self, token: str) -> list[dict]:
        s = self.settings
        url = f"{s.unified_base}/{s.unified_version}/me/assigned_instagram_accounts"
        async with self.client() as client:
            body = await graph_get(client, url, token, {"fields": "id,username"})
        data = body.get("data")
        return [a for a in data if isinstance(a, dict)] if isinstance(data, list) else []

    async def lookup(self, username: str) -> dict:
        token = self._token()
        if not token:
            raise NotConfigured() if not self.configured else AuthRequired()
        s = self.settings
        accounts = await self._assigned(token)
        match = next(
            (a for a in accounts if str(a.get("username", "")).lower() == username.lower()),
            None,
        )
        if not match or not match.get("id"):
            raise AccountNotAssigned()
        fields = f"{PROFILE_FIELDS},media.limit(12){{{MEDIA_FIELDS}}}"
        url = f"{s.unified_base}/{s.unified_version}/{match['id']}"
        async with self.client() as client:
            data = await graph_get(client, url, token, {"fields": fields})
        if not data.get("username"):
            raise UpstreamError()
        return normalize_profile(data)
