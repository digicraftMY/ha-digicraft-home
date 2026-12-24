from __future__ import annotations

from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DigicraftHub, SecurityLevel
from .const import CONF_KEY, CONF_LEVEL
from .coordinator import DigicraftConfigEntry, DigicraftCoordinator

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON]


async def async_setup_entry(hass: HomeAssistant, entry: DigicraftConfigEntry) -> bool:
    hub = DigicraftHub(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_KEY],
        SecurityLevel(entry.data[CONF_LEVEL]),
    )
    coordinator = DigicraftCoordinator(hass, entry, hub)
    await coordinator.async_refresh()
    coordinator.async_register_device()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DigicraftConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
