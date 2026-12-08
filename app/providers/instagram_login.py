"""Business Login for Instagram. Can only read the authorising account."""
import contextlib
import time
from urllib.parse import urlencode

import httpx

from ..tokens import TokenStore
from .base import MEDIA_FIELDS, Provider, graph_get, normalize_profile
from .errors import (
    AuthRequired,
    LoginScopeLimited,
    NotConfigured,
    OAuthFailed,
    UpstreamError,
)

LOGIN_FIELDS = (
    "user_id,username,name,account_type,biography,website,profile_picture_url,"
    "followers_count,follows_count,media_count"
)


class InstagramLoginProvider(Provider):
    name = "instagram_login"
    source = "instagram_login"
    source_label = "Instagram API (Instagram Login)"
    supports_oauth = True

    def __init__(self, settings):
        super().__init__(settings)
        self.store = TokenStore(settings.data_dir / "instagram_login.db")

    @property
    def oauth_configured(self) -> bool:
        return bool(self.settings.login_app_id and self.settings.login_app_secret)

    def _token(self) -> str | None:
        if self.settings.login_token:
            return self.settings.login_token
        stored = self.store.load()
        return stored["access_token"] if stored else None

    @property
    def configured(self) -> bool:
        return bool(self.settings.login_token) or self.oauth_configured

    @property
    def connected(self) -> bool:
        return self._token() is not None

    def token_status(self) -> str:
        if not self._token():
            return "missing"
        stored = None if self.settings.login_token else self.store.load()
        if stored and stored["expires_at"] and stored["expires_at"] < time.time():
            return "expired"
        return "valid"

    def start_url(self, state: str) -> str:
        s = self.settings
        if not self.oauth_configured:
            raise NotConfigured()
        query = urlencode({
            "client_id": s.login_app_id,
            "redirect_uri": s.login_redirect,
            "response_type": "code",
            "scope": "instagram_business_basic",
            "state": state,
        })
        return f"{s.login_auth_base}/oauth/authorize?{query}"

    async def exchange(self, code: str) -> str | None:
        s = self.settings
        try:
            async with self.client() as client:
                short = await client.post(f"{s.login_auth_base}/oauth/access_token", data={
                    "client_id": s.login_app_id, "client_secret": s.login_app_secret,
                    "grant_type": "authorization_code", "redirect_uri": s.login_redirect,
                    "code": code,
                })
                short_body = short.json()
                short_token = short_body.get("access_token") if isinstance(short_body, dict) else None
                if short.status_code >= 400 or not short_token:
                    raise OAuthFailed()
                long = await client.get(f"{s.login_base}/access_token", params={
                    "grant_type": "ig_exchange_token", "client_secret": s.login_app_secret,
                }, headers={"Authorization": f"Bearer {short_token}"})
                long_body = long.json()
        except (httpx.HTTPError, ValueError):
            raise OAuthFailed() from None
        token = long_body.get("access_token") if isinstance(long_body, dict) else None
        if long.status_code >= 400 or not token:
            raise OAuthFailed()
        username = None
        with contextlib.suppress(Exception):
            async with self.client() as client:
                me = await graph_get(client, f"{s.login_base}/me", token,
                                     {"fields": "user_id,username"})
            username = me.get("username")
        self.store.save(token, username=username, expires_in=long_body.get("expires_in"))
        return username

    def disconnect(self) -> None:
        self.store.clear()

    async def lookup(self, username: str) -> dict:
        token = self._token()
        if not token:
            raise NotConfigured() if not self.configured else AuthRequired()
        s = self.settings
        async with self.client() as client:
            me = await graph_get(client, f"{s.login_base}/{s.login_version}/me", token,
                                 {"fields": LOGIN_FIELDS})
            if str(me.get("username", "")).lower() != username.lower():
                raise LoginScopeLimited()
            media = await graph_get(
                client, f"{s.login_base}/{s.login_version}/me/media", token,
                {"fields": MEDIA_FIELDS, "limit": 12},
            )
        if not me.get("username"):
            raise UpstreamError()
        return normalize_profile(me, media.get("data") or [])
