"""Unified Login for assigned accounts, Business Discovery for the rest."""
from .base import Provider
from .errors import AccountNotAssigned


class DualProvider(Provider):
    name = "dual"
    source = "dual"
    source_label = "Instagram API"
    supports_oauth = True

    def __init__(self, settings, unified, graph):
        super().__init__(settings)
        self.unified = unified
        self.graph = graph
        self.source = unified.source

    @property
    def configured(self) -> bool:
        return self.unified.configured and self.graph.configured

    @property
    def connected(self) -> bool:
        return self.unified.connected or self.graph.configured

    def token_status(self) -> str:
        return self.unified.token_status()

    def statuses(self) -> dict:
        return {
            "unified_login": self.unified.token_status(),
            "graph": "valid" if self.graph.configured else "missing",
        }

    # OAuth belongs to Unified Login.
    def start_url(self, state):
        return self.unified.start_url(state)

    async def exchange(self, code):
        return await self.unified.exchange(code)

    def disconnect(self):
        self.unified.disconnect()

    async def lookup(self, username: str) -> dict:
        """Fall back only when the account is not assigned; never on other errors."""
        try:
            profile = await self.unified.lookup(username)
            profile["_source"] = self.unified
            return profile
        except AccountNotAssigned:
            if not self.graph.configured:
                raise
        profile = await self.graph.lookup(username)
        profile["_source"] = self.graph
        return profile
