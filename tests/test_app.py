import asyncio
import os
import tempfile
import unittest
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.providers.dual import DualProvider
from app.providers.errors import AccountNotAssigned, NotFound, RateLimited
from app.providers.graph import GraphProvider
from app.providers.unified_login import UnifiedLoginProvider

BD = {"business_discovery": {
    "username": "nasa", "name": "NASA", "followers_count": 5, "website": "javascript:x",
    "media": {"data": [{"id": "1", "media_url": "https://x.cdninstagram.com/a.jpg",
                        "permalink": "https://instagram.com/p/1"}]},
}}


def make_settings(**env) -> Settings:
    tmp = tempfile.mkdtemp()
    old = dict(os.environ)
    for key in list(os.environ):
        if key.startswith(("IG_", "THIRD_", "PROVIDER", "OAUTH_")):
            del os.environ[key]
    os.environ.update({"DATA_DIR": tmp, **env})
    try:
        return Settings()
    finally:
        os.environ.clear()
        os.environ.update(old)


def mocked(provider, handler):
    provider.client = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return provider


class GraphTests(unittest.TestCase):
    def provider(self, handler):
        s = make_settings(IG_ACCESS_TOKEN="tok", IG_BUSINESS_ACCOUNT_ID="1")
        return mocked(GraphProvider(s), handler)

    def test_parse_and_header_token(self):
        seen = {}

        def handler(req):
            seen["auth"] = req.headers["authorization"]
            seen["url"] = str(req.url)
            return httpx.Response(200, json=BD)

        profile = asyncio.run(self.provider(handler).lookup("nasa"))
        self.assertEqual(seen["auth"], "Bearer tok")
        self.assertNotIn("tok", seen["url"])
        self.assertEqual(profile["username"], "nasa")
        self.assertIsNone(profile["website"])
        self.assertIsNone(profile["biography"])
        self.assertEqual(len(profile["media"]), 1)

    def test_errors(self):
        def nf(req):
            return httpx.Response(400, json={"error": {"code": 110, "error_subcode": 2207013,
                                                       "message": "Invalid user id"}})

        def rl(req):
            return httpx.Response(400, json={"error": {"code": 4, "message": "limit"}})

        with self.assertRaises(NotFound):
            asyncio.run(self.provider(nf).lookup("nobody"))
        with self.assertRaises(RateLimited):
            asyncio.run(self.provider(rl).lookup("nasa"))


class DualTests(unittest.TestCase):
    def build(self, graph_handler=None):
        s = make_settings(IG_UNIFIED_ACCESS_TOKEN="u", IG_ACCESS_TOKEN="g", IG_BUSINESS_ACCOUNT_ID="1")

        def unified(req):
            if req.url.path.endswith("assigned_instagram_accounts"):
                return httpx.Response(200, json={"data": [{"id": "9", "username": "mine"}]})
            return httpx.Response(200, json={"username": "mine"})

        u = mocked(UnifiedLoginProvider(s), unified)
        g = mocked(GraphProvider(s), graph_handler or (lambda r: httpx.Response(200, json=BD)))
        return DualProvider(s, u, g)

    def test_assigned_uses_unified(self):
        profile = asyncio.run(self.build().lookup("mine"))
        self.assertEqual(profile["_source"].name, "unified_login")

    def test_unassigned_falls_back(self):
        profile = asyncio.run(self.build().lookup("nasa"))
        self.assertEqual(profile["_source"].name, "graph")

    def test_no_fallback_without_graph(self):
        d = self.build()
        d.graph.settings = make_settings(IG_UNIFIED_ACCESS_TOKEN="u")
        with self.assertRaises(AccountNotAssigned):
            asyncio.run(d.lookup("nasa"))


class AppTests(unittest.TestCase):
    def client(self, **env):
        s = make_settings(PROVIDER="graph", IG_ACCESS_TOKEN="t", IG_BUSINESS_ACCOUNT_ID="1", **env)
        p = mocked(GraphProvider(s), lambda r: httpx.Response(200, json=BD))
        self.settings = s
        return TestClient(create_app(s, p))

    def test_pages_and_api(self):
        c = self.client()
        self.assertEqual(c.get("/").status_code, 200)
        self.assertEqual(c.get("/es/").status_code, 200)
        r = c.get("/api/profile/nasa")
        self.assertEqual(r.json()["verification_status"], "verified")
        self.assertIn("@nasa", c.get("/nasa/").text)
        self.assertEqual(c.get("/api/health").json()["token_status"], "valid")
        db = Path(self.settings.data_dir) / "lookups.db"
        self.assertTrue(db.exists())

    def test_mismatch(self):
        c = self.client()
        self.assertEqual(c.get("/api/profile/other").json()["verification_status"], "mismatch")

    def test_name_search_unsupported(self):
        r = self.client().get("/api/search", params={"q": "nasa agency"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"], "name_search_unsupported")

    def test_download_allowlist(self):
        c = self.client()
        for url in ("http://x.cdninstagram.com/a", "https://evil.com/a", "https://fbcdn.net.evil.com/a"):
            self.assertEqual(c.get("/api/download", params={"u": url}).status_code, 400)

    def test_not_configured(self):
        s = make_settings()
        r = TestClient(create_app(s)).get("/api/profile/nasa")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["message"], "Instagram API not configured.")

    def test_oauth_locked_and_state(self):
        s = make_settings(PROVIDER="unified_login", IG_UNIFIED_APP_ID="a", IG_UNIFIED_APP_SECRET="b",
                          IG_UNIFIED_CONFIG_ID="c", OAUTH_SETUP_KEY="k")
        c = TestClient(create_app(s), follow_redirects=False)
        self.assertEqual(c.get("/auth/start").status_code, 403)
        r = c.get("/auth/start", params={"key": "k"})
        self.assertEqual(r.status_code, 302)
        self.assertIn("config_id=c", r.headers["location"])
        self.assertEqual(c.get("/auth/callback", params={"code": "x", "state": "bad"}).status_code, 400)
        mode = oct((Path(s.data_dir) / "unified_login.db").stat().st_mode & 0o777) \
            if (Path(s.data_dir) / "unified_login.db").exists() else "0o600"
        self.assertEqual(mode, "0o600")


if __name__ == "__main__":
    unittest.main()
