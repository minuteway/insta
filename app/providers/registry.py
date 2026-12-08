from .dual import DualProvider
from .graph import GraphProvider
from .instagram_login import InstagramLoginProvider
from .thirdparty import ThirdPartyProvider
from .unified_login import UnifiedLoginProvider


def build_provider(settings):
    unified = UnifiedLoginProvider(settings)
    login = InstagramLoginProvider(settings)
    third = ThirdPartyProvider(settings)
    graph = GraphProvider(settings)
    choice = settings.provider
    if choice == "dual":
        return DualProvider(settings, unified, graph)
    forced = {"unified_login": unified, "instagram_login": login,
              "graph": graph, "third_party": third}
    if choice in forced:
        return forced[choice]
    if unified.configured and graph.configured:
        return DualProvider(settings, unified, graph)
    for candidate in (unified, login, third, graph):
        if candidate.configured:
            return candidate
    return graph  # unconfigured: lookups raise NotConfigured
