"""Business Discovery through the Graph API (Facebook Login)."""
from .base import MEDIA_FIELDS, PROFILE_FIELDS, Provider, graph_get, normalize_profile
from .errors import NotConfigured, NotFound


class GraphProvider(Provider):
    name = "graph"
    source = "graph_business_discovery"
    source_label = "Instagram Graph API (Business Discovery)"

    @property
    def configured(self) -> bool:
        s = self.settings
        return bool(s.graph_token and s.graph_account)

    async def lookup(self, username: str) -> dict:
        if not self.configured:
            raise NotConfigured()
        s = self.settings
        fields = (
            f"business_discovery.username({username})"
            f"{{{PROFILE_FIELDS},media.limit(12){{{MEDIA_FIELDS}}}}}"
        )
        url = f"{s.graph_base}/{s.graph_version}/{s.graph_account}"
        async with self.client() as client:
            body = await graph_get(client, url, s.graph_token, {"fields": fields})
        data = body.get("business_discovery")
        if not isinstance(data, dict):
            raise NotFound()
        return normalize_profile(data)
