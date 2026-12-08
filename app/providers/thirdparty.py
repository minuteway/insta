"""Opt-in adapter for a licensed vendor.

Contract: GET {THIRD_PARTY_API_URL}/profile?username=<name> with
`Authorization: Bearer <key>` returns JSON with at least `username`.
Optional: name, biography, website, profile_picture_url, followers_count,
follows_count, media_count, media (list). 404 means not found. Name search,
when enabled, is GET /search?q=<text> returning {"username": ...}.
"""
import httpx

from .base import Provider, normalize_profile
from .errors import (
    AuthRequired,
    NameSearchUnsupported,
    NotConfigured,
    NotFound,
    RateLimited,
    UpstreamError,
)


class ThirdPartyProvider(Provider):
    name = "third_party"
    source = "third_party"
    source_label = "Licensed third-party provider"

    @property
    def configured(self) -> bool:
        return bool(self.settings.third_party_url and self.settings.third_party_key)

    @property
    def supports_name_search(self) -> bool:  # type: ignore[override]
        return self.settings.third_party_name_search

    async def _get(self, path: str, params: dict) -> dict:
        s = self.settings
        try:
            async with self.client() as client:
                resp = await client.get(
                    f"{s.third_party_url}{path}", params=params,
                    headers={"Authorization": f"Bearer {s.third_party_key}"},
                )
        except httpx.HTTPError:
            raise UpstreamError() from None
        if resp.status_code == 404:
            raise NotFound()
        if resp.status_code in (401, 403):
            raise AuthRequired()
        if resp.status_code == 429:
            raise RateLimited()
        if resp.status_code >= 400:
            raise UpstreamError()
        try:
            body = resp.json()
        except ValueError:
            raise UpstreamError() from None
        if not isinstance(body, dict) or not body.get("username"):
            raise UpstreamError()
        return body

    async def lookup(self, username: str) -> dict:
        if not self.configured:
            raise NotConfigured()
        return normalize_profile(await self._get("/profile", {"username": username}))

    async def search(self, text: str) -> dict:
        if not self.configured:
            raise NotConfigured()
        if not self.supports_name_search:
            raise NameSearchUnsupported()
        return normalize_profile(await self._get("/search", {"q": text}))
