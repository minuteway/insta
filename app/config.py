"""Settings read from the environment. A local .env is loaded; real env vars win."""
import os
from pathlib import Path


def _load_dotenv(path: Path = Path(".env")) -> None:
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


class Settings:
    def __init__(self) -> None:
        self.provider = env("PROVIDER", "auto").lower()
        self.base_url = env("BASE_URL", "http://localhost:8000").rstrip("/")
        self.data_dir = Path(env("DATA_DIR", "data"))
        self.cache_ttl = int(env("CACHE_TTL_PROFILE", "900") or 900)
        self.rate_limit = int(env("RATE_LIMIT_PER_MINUTE", "60") or 60)
        self.timeout = float(env("REQUEST_TIMEOUT", "15") or 15)
        self.oauth_setup_key = env("OAUTH_SETUP_KEY")

        self.unified_app_id = env("IG_UNIFIED_APP_ID")
        self.unified_app_secret = env("IG_UNIFIED_APP_SECRET")
        self.unified_config_id = env("IG_UNIFIED_CONFIG_ID")
        self.unified_redirect = env("IG_UNIFIED_REDIRECT_URI") or f"{self.base_url}/auth/callback"
        self.unified_token = env("IG_UNIFIED_ACCESS_TOKEN")
        self.unified_base = env("IG_UNIFIED_API_BASE", "https://graph.facebook.com").rstrip("/")
        self.unified_version = env("IG_UNIFIED_VERSION", "v23.0")

        self.login_app_id = env("IG_LOGIN_APP_ID")
        self.login_app_secret = env("IG_LOGIN_APP_SECRET")
        self.login_redirect = (
            env("IG_LOGIN_REDIRECT_URI") or f"{self.base_url}/oauth/instagram/callback"
        )
        self.login_token = env("IG_LOGIN_ACCESS_TOKEN")
        self.login_base = env("IG_LOGIN_API_BASE", "https://graph.instagram.com").rstrip("/")
        self.login_auth_base = env("IG_LOGIN_AUTH_BASE", "https://api.instagram.com").rstrip("/")
        self.login_version = env("IG_LOGIN_VERSION", "v23.0")

        self.graph_token = env("IG_ACCESS_TOKEN")
        self.graph_account = env("IG_BUSINESS_ACCOUNT_ID")
        self.graph_version = env("IG_API_VERSION", "v21.0")
        self.graph_base = env("IG_GRAPH_BASE", "https://graph.facebook.com").rstrip("/")

        self.third_party_url = env("THIRD_PARTY_API_URL").rstrip("/")
        self.third_party_key = env("THIRD_PARTY_API_KEY")
        self.third_party_name_search = env("THIRD_PARTY_NAME_SEARCH", "false").lower() == "true"


def get_settings() -> Settings:
    return Settings()
