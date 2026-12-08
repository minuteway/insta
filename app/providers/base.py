import re
from typing import Any

import httpx

from .errors import ProviderError, UpstreamError, map_graph_error

USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")
PROFILE_FIELDS = (
    "username,name,biography,website,profile_picture_url,"
    "followers_count,follows_count,media_count"
)
MEDIA_FIELDS = (
    "id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,"
    "like_count,comments_count"
)


def safe_url(value: Any) -> str | None:
    """Keep only http(s) URLs from a source."""
    if isinstance(value, str) and value.lower().startswith(("http://", "https://")):
        return value
    return None


def normalize_media(item: dict) -> dict:
    return {
        "id": item.get("id"),
        "caption": item.get("caption"),
        "media_type": item.get("media_type"),
        "media_url": safe_url(item.get("media_url")),
        "thumbnail_url": safe_url(item.get("thumbnail_url")),
        "permalink": safe_url(item.get("permalink")),
        "timestamp": item.get("timestamp"),
        "like_count": item.get("like_count"),
        "comments_count": item.get("comments_count"),
    }


def normalize_profile(data: dict, media: list | None = None) -> dict:
    """Map source fields to the profile shape. Missing values stay None."""
    media = media if media is not None else (data.get("media") or {}).get("data") or []
    return {
        "username": data.get("username"),
        "name": data.get("name") or None,
        "biography": data.get("biography") or None,
        "website": safe_url(data.get("website")),
        "profile_picture_url": safe_url(data.get("profile_picture_url")),
        "account_type": data.get("account_type"),
        "followers_count": data.get("followers_count"),
        "follows_count": data.get("follows_count"),
        "media_count": data.get("media_count"),
        "media": [normalize_media(m) for m in media if isinstance(m, dict)],
    }


async def graph_get(
    client: httpx.AsyncClient, url: str, token: str, params: dict | None = None
) -> dict:
    """GET a Graph endpoint. The token travels only in the Authorization header."""
    try:
        resp = await client.get(
            url, params=params, headers={"Authorization": f"Bearer {token}"}
        )
    except httpx.HTTPError:
        raise UpstreamError() from None
    try:
        body = resp.json()
    except ValueError:
        body = None
    if resp.status_code >= 400 or (isinstance(body, dict) and "error" in body):
        raise map_graph_error(resp.status_code, body)
    if not isinstance(body, dict):
        raise UpstreamError()
    return body


class Provider:
    name = "base"
    source = "base"
    source_label = "Instagram"
    supports_oauth = False
    supports_name_search = False

    def __init__(self, settings):
        self.settings = settings

    @property
    def configured(self) -> bool:
        return False

    @property
    def connected(self) -> bool:
        return self.configured

    def token_status(self) -> str:
        return "valid" if self.configured else "missing"

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.settings.timeout, follow_redirects=False)

    async def lookup(self, username: str) -> dict:
        raise ProviderError()
