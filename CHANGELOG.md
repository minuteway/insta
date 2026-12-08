# Changelog

## 2026-12-08

### Added
- Railway deployment: `$PORT`-aware Dockerfile, `railway.json` healthcheck and
  single-replica policy, `/data` volume convention, and `docs/DEPLOY_RAILWAY.md`.

### Fixed
- App tests no longer use production stores or the live provider; they run in a
  temporary directory and stay offline. `data/lookups.db` is no longer written by tests.
- Profile pages no longer emit hreflang links to unrelated landing pages.

### Added
- JSON-LD: WebSite and Organization sitewide, ProfilePage/Person on profiles.
- Open Graph `site_name`, `locale`, `profile` type; Twitter card metadata.
- Sitemap `lastmod`, priorities and hreflang alternates with `x-default`.
- Gzip compression for responses over 500 bytes.
- One-day cache for `/static/` assets and basic security headers
  (`X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`).
- `docs/AUDIT.md` with capabilities, limitations, costs and roadmap.

### Earlier
- Dual Unified Login + Business Discovery provider with strict fallback.
- Unified Login OAuth and Instagram Login OAuth.
- Token store, TTL cache, rate limiting, download proxy, five languages.
