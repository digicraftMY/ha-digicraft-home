from __future__ import annotations

import asyncio
from dataclasses import dataclass

from zeroconf import IPVersion, ServiceStateChange, Zeroconf
from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo

from homeassistant.components import zeroconf
from homeassistant.core import HomeAssistant

from .api import normalize_mac
from .const import SERVICE_TYPE

BROWSE_TIME = 3
RESOLVE_TIMEOUT = 3000


@dataclass(frozen=True, slots=True)
class DiscoveredHub:
    mac: str
    host: str
    hostname: str


async def async_discover(hass: HomeAssistant) -> list[DiscoveredHub]:
    aiozc = await zeroconf.async_get_async_instance(hass)
    names: set[str] = set()

    def on_change(
        zeroconf: Zeroconf, service_type: str, name: str, state_change: ServiceStateChange
    ) -> None:
        if state_change is ServiceStateChange.Removed:
            names.discard(name)
        else:
            names.add(name)

    browser = AsyncServiceBrowser(aiozc.zeroconf, SERVICE_TYPE, handlers=[on_change])
    try:
        await asyncio.sleep(BROWSE_TIME)
    finally:
        await browser.async_cancel()

    async def resolve(name: str) -> DiscoveredHub | None:
        info = AsyncServiceInfo(SERVICE_TYPE, name)
        if not await info.async_request(aiozc.zeroconf, RESOLVE_TIMEOUT):
            return None
        addresses = info.parsed_addresses(IPVersion.V4Only)
        mac = normalize_mac(info.decoded_properties.get("mac") or "")
        if not addresses or mac is None:
            return None
        hostname = (info.server or "").rstrip(".").lower()
        return DiscoveredHub(mac, addresses[0], hostname)

    hubs = await asyncio.gather(*(resolve(name) for name in sorted(names)))
    return [hub for hub in hubs if hub is not None]
