import hmac
import logging
import re
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import get_settings
from .providers.base import USERNAME_RE
from .providers.errors import (
    NameSearchUnsupported,
    NotConfigured,
    OAuthFailed,
    ProviderError,
    SetupLocked,
    UpstreamError,
)
from .providers.registry import build_provider

# Never let HTTP client logs carry request details.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

BASE_DIR = Path(__file__).parent
LANGS = {
    "en": {"title": "Instagram profile viewer", "sub": "Look up a public Instagram professional account by username.",
           "placeholder": "username", "button": "Look up"},
    "es": {"title": "Visor de perfiles de Instagram", "sub": "Busca una cuenta profesional pública de Instagram por nombre de usuario.",
           "placeholder": "usuario", "button": "Buscar"},
    "de": {"title": "Instagram-Profilansicht", "sub": "Suche ein öffentliches Instagram-Profil per Benutzername.",
           "placeholder": "Benutzername", "button": "Suchen"},
    "fr": {"title": "Visionneuse de profils Instagram", "sub": "Recherchez un compte professionnel Instagram public par nom d'utilisateur.",
           "placeholder": "nom d'utilisateur", "button": "Rechercher"},
    "it": {"title": "Visualizzatore di profili Instagram", "sub": "Cerca un account professionale Instagram pubblico per nome utente.",
           "placeholder": "nome utente", "button": "Cerca"},
}
RESERVED = {"api", "oauth", "auth", "static", "data", "robots.txt", "sitemap.xml", "favicon.ico"}
CDN_SUFFIXES = (".cdninstagram.com", ".fbcdn.net")
DOWNLOAD_LIMIT = 50 * 1024 * 1024


class Audit:
    def __init__(self, path: Path):
        self.path = path

    def _conn(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS lookups (id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " requested_username TEXT, returned_username TEXT, source TEXT,"
            " retrieved_at TEXT, verification_status TEXT, profile_url TEXT, status TEXT)"
        )
        return conn

    def write(self, requested, returned, source, retrieved_at, verification, profile_url, status):
        try:
            with self._conn() as conn:
                conn.execute(
                    "INSERT INTO lookups (requested_username, returned_username, source,"
                    " retrieved_at, verification_status, profile_url, status)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (requested, returned, source, retrieved_at, verification, profile_url, status),
                )
        except sqlite3.Error:
            logging.getLogger(__name__).warning("audit write failed")


def create_app(settings=None, provider=None) -> FastAPI:
    settings = settings or get_settings()
    provider = provider or build_provider(settings)
    audit = Audit(settings.data_dir / "lookups.db")
    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    cache: dict[str, tuple[float, dict]] = {}
    hits: dict[str, deque] = defaultdict(deque)
    https = settings.base_url.startswith("https://")

    app = FastAPI(title="InstaStoriesViewer", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.provider = provider
    app.state.cache = cache
    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        if request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "public, max-age=86400"
        return response

    # ---- helpers -------------------------------------------------------
    def limited(request: Request) -> bool:
        ip = request.client.host if request.client else "unknown"
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            ip = fwd.split(",")[0].strip()
        now = time.monotonic()
        window = hits[ip]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= settings.rate_limit:
            return True
        window.append(now)
        return False

    def err_json(exc: ProviderError) -> JSONResponse:
        return JSONResponse({"error": exc.code, "message": exc.message}, status_code=exc.status)

    def err_page(request: Request, exc: ProviderError, username: str | None = None):
        return templates.TemplateResponse(
            request, "error.html",
            {"error": exc, "username": username, "base_url": settings.base_url,
             "lang": "en", "t": LANGS["en"]},
            status_code=exc.status,
        )

    async def resolve(raw: str) -> dict:
        """Look up a username (or a name) and attach provenance. Raises ProviderError."""
        text = raw.strip().lstrip("@")
        if not text:
            raise NameSearchUnsupported()
        name_search = not USERNAME_RE.match(text)
        key = text.lower()
        hit = cache.get(key)
        if hit and time.time() - hit[0] < settings.cache_ttl:
            return hit[1]
        requested = text
        source = provider
        try:
            if name_search:
                if not getattr(provider, "supports_name_search", False) or not hasattr(provider, "search"):
                    raise NameSearchUnsupported()
                profile = await provider.search(text)
            else:
                profile = await provider.lookup(text)
        except ProviderError as exc:
            audit.write(requested, None, provider.source, _now(), None, None, exc.code)
            raise
        except Exception:  # noqa: BLE001
            audit.write(requested, None, provider.source, _now(), None, None, "upstream")
            raise UpstreamError() from None
        source = profile.pop("_source", provider)
        returned = profile.get("username")
        if name_search:
            verification = "unverified"
        elif returned and returned.lower() == text.lower():
            verification = "verified"
        else:
            verification = "mismatch"
        profile["source"] = source.source
        profile["source_label"] = source.source_label
        profile["retrieved_at"] = _now()
        profile["verification_status"] = verification
        profile["profile_url"] = f"https://www.instagram.com/{returned}/" if returned else None
        audit.write(requested, returned, source.source, profile["retrieved_at"], verification,
                    profile["profile_url"], "ok")
        if verification != "mismatch":
            cache[key] = (time.time(), profile)
        return profile

    def _now() -> str:
        return datetime.now(UTC).isoformat(timespec="seconds")

    # ---- crawler files ---------------------------------------------------
    @app.get("/robots.txt")
    async def robots():
        body = f"User-agent: *\nDisallow: /api/\nDisallow: /auth/\nDisallow: /oauth/\nSitemap: {settings.base_url}/sitemap.xml\n"
        return Response(body, media_type="text/plain")

    @app.get("/sitemap.xml")
    async def sitemap():
        today = datetime.now(UTC).date().isoformat()
        alts = "".join(
            f'<xhtml:link rel="alternate" hreflang="{c}" href="{settings.base_url}/{"" if c == "en" else c + "/"}"/>'
            for c in LANGS
        ) + f'<xhtml:link rel="alternate" hreflang="x-default" href="{settings.base_url}/"/>'
        urls = "".join(
            f"<url><loc>{settings.base_url}/{'' if c == 'en' else c + '/'}</loc>"
            f"<lastmod>{today}</lastmod><priority>{'1.0' if c == 'en' else '0.8'}</priority>{alts}</url>"
            for c in LANGS
        )
        xml = ('<?xml version="1.0" encoding="UTF-8"?>'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
               f'xmlns:xhtml="http://www.w3.org/1999/xhtml">{urls}</urlset>')
        return Response(xml, media_type="application/xml")

    # ---- API ---------------------------------------------------------------
    @app.get("/api/health")
    async def health():
        body = {
            "status": "ok",
            "provider": provider.name,
            "configured": provider.configured,
            "connected": provider.connected,
            "token_status": provider.token_status(),
        }
        if hasattr(provider, "statuses"):
            body["providers"] = provider.statuses()
        return body

    @app.get("/api/search")
    async def api_search(request: Request, q: str = ""):
        if limited(request):
            return JSONResponse({"error": "rate_limit", "message": "Too many requests."}, status_code=429)
        try:
            profile = await resolve(q)
        except ProviderError as exc:
            return err_json(exc)
        return {"username": profile["username"], "url": f"/{profile['username']}/",
                "verification_status": profile["verification_status"],
                "source": profile["source"]}

    @app.get("/api/profile/{username}")
    async def api_profile(request: Request, username: str):
        if limited(request):
            return JSONResponse({"error": "rate_limit", "message": "Too many requests."}, status_code=429)
        try:
            return await resolve(username)
        except ProviderError as exc:
            return err_json(exc)

    @app.get("/api/download")
    async def api_download(u: str = "", name: str = ""):
        parsed = urlparse(u)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not host.endswith(CDN_SUFFIXES):
            return JSONResponse({"error": "bad_url", "message": "URL not allowed."}, status_code=400)
        try:
            async with httpx.AsyncClient(timeout=settings.timeout, follow_redirects=False) as client:
                resp = await client.get(u)
        except httpx.HTTPError:
            return err_json(UpstreamError())
        if resp.status_code != 200 or len(resp.content) > DOWNLOAD_LIMIT:
            return err_json(UpstreamError())
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", name or "instagram-media")[:80] or "instagram-media"
        return Response(
            resp.content,
            media_type=resp.headers.get("content-type", "application/octet-stream"),
            headers={"Content-Disposition": f'attachment; filename="{safe}"'},
        )

    # ---- OAuth ---------------------------------------------------------------
    def _check_setup(key: str | None) -> None:
        if settings.oauth_setup_key:
            if not key or not hmac.compare_digest(key, settings.oauth_setup_key):
                raise SetupLocked()
        elif provider.connected and getattr(provider, "supports_oauth", False):
            raise SetupLocked()

    async def oauth_start(request: Request, key: str | None = None):
        if not getattr(provider, "supports_oauth", False):
            return err_page(request, NotConfigured())
        try:
            _check_setup(key)
            state = secrets.token_urlsafe(24)
            target = provider.start_url(state)
        except ProviderError as exc:
            return err_page(request, exc)
        response = RedirectResponse(target, status_code=302)
        response.set_cookie("oauth_state", state, max_age=600, httponly=True,
                            samesite="lax", secure=https)
        return response

    async def oauth_callback(request: Request, code: str = "", state: str = "", error: str = ""):
        cookie = request.cookies.get("oauth_state", "")
        if error or not code or not cookie or not hmac.compare_digest(cookie, state):
            return err_page(request, OAuthFailed())
        try:
            username = await provider.exchange(code)
        except ProviderError as exc:
            return err_page(request, exc)
        response = RedirectResponse(f"/{username}/" if username else "/", status_code=303)
        response.delete_cookie("oauth_state")
        return response

    async def oauth_disconnect(request: Request, key: str | None = None):
        try:
            if settings.oauth_setup_key and (
                not key or not hmac.compare_digest(key, settings.oauth_setup_key)
            ):
                raise SetupLocked()
            if getattr(provider, "supports_oauth", False):
                provider.disconnect()
        except ProviderError as exc:
            return err_json(exc)
        cache.clear()
        return {"status": "disconnected"}

    for prefix in ("/auth", "/oauth/instagram"):
        app.add_api_route(f"{prefix}/start", oauth_start, methods=["GET"], include_in_schema=False)
        app.add_api_route(f"{prefix}/callback", oauth_callback, methods=["GET"], include_in_schema=False)
        app.add_api_route(f"{prefix}/disconnect", oauth_disconnect, methods=["POST"], include_in_schema=False)

    # ---- pages -----------------------------------------------------------------
    def landing(request: Request, lang: str):
        return templates.TemplateResponse(
            request, "landing.html",
            {"lang": lang, "t": LANGS[lang], "langs": list(LANGS), "base_url": settings.base_url},
        )

    @app.get("/", response_class=HTMLResponse)
    async def home(request: Request):
        return landing(request, "en")

    @app.get("/{slug}/", response_class=HTMLResponse)
    async def page(request: Request, slug: str):
        if slug in LANGS:
            return landing(request, slug)
        if slug.lower() in RESERVED or not USERNAME_RE.match(slug):
            return Response("Not found", status_code=404, media_type="text/plain")
        if limited(request):
            return Response("Too many requests", status_code=429, media_type="text/plain")
        try:
            profile = await resolve(slug)
        except ProviderError as exc:
            return err_page(request, exc, slug)
        return templates.TemplateResponse(
            request, "profile.html",
            {"profile": profile, "base_url": settings.base_url, "lang": "en",
             "t": LANGS["en"], "quote": quote},
        )

    return app


app = create_app()
