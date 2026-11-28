"""Registry of supported procurement portal adapters"""

from app.collectors.portal_adapters.base import PortalAdapter
from app.collectors.portal_adapters.bonfire import BonfireAdapter

ADAPTERS: dict[str, type[PortalAdapter]] = {
    "euna_bonfire": BonfireAdapter,
}

def get_adapter(provider: str) -> PortalAdapter | None:
    """Returns an adapter for a supported provider."""

    adapter_class = ADAPTERS.get(provider)

    if adapter_class is None:
        return None

    return adapter_class()

def supported_providers() -> tuple[str, ...]:
    """Returns all registered procurement providers"""

    return tuple(sorted(ADAPTERS))