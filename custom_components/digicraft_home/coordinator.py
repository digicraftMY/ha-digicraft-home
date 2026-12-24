from __future__ import annotations

from collections.abc import Awaitable
from datetime import timedelta
import logging
import time

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    DigicraftHub,
    HubAuthError,
    HubBusyError,
    HubConnectionError,
    HubError,
    HubInfo,
)
from .const import (
    CONF_KEY,
    CONF_LEVEL,
    DOMAIN,
    FULL_CHECK_INTERVAL,
    MANUFACTURER,
    PING_INTERVAL,
    RETRY_COUNT,
    RETRY_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type DigicraftConfigEntry = ConfigEntry[DigicraftCoordinator]


@callback
def async_save_security(
    hass: HomeAssistant, entry: DigicraftConfigEntry, hub: DigicraftHub
) -> None:
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_KEY: hub.key, CONF_LEVEL: int(hub.level)}
    )


class DigicraftCoordinator(DataUpdateCoordinator[HubInfo]):
    config_entry: DigicraftConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: DigicraftConfigEntry, hub: DigicraftHub
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=PING_INTERVAL,
        )
        self.hub = hub
        self.online = False
        self._next_full_check = 0.0
        self._failed_pings = 0

    @callback
    def _set_online(self, online: bool) -> None:
        if online != self.online:
            self.online = online
            self.async_update_listeners()

    @callback
    def async_register_device(self) -> None:
        entry = self.config_entry
        assert entry.unique_id
        details = {}
        if self.data:
            details = {
                "model_id": self.data.model,
                "sw_version": self.data.firmware,
                "hw_version": self.data.hardware,
            }
        dr.async_get(self.hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, entry.unique_id)},
            connections={(dr.CONNECTION_NETWORK_MAC, dr.format_mac(entry.unique_id))},
            manufacturer=MANUFACTURER,
            model="IoTHub v2",
            name=entry.title,
            **details,
        )

    async def _async_update_data(self) -> HubInfo:
        started = time.monotonic()
        self.update_interval = PING_INTERVAL
        try:
            await self.hub.ping()
            if self.last_update_success and self.data and started < self._next_full_check:
                self._failed_pings = 0
                self._set_online(True)
                return self.data
            info = await self.hub.get_info()
            self._failed_pings = 0
        except HubConnectionError as err:
            if self.online and self._failed_pings < RETRY_COUNT:
                self._failed_pings += 1
                elapsed = timedelta(seconds=time.monotonic() - started)
                self.update_interval = max(RETRY_INTERVAL - elapsed, timedelta(seconds=1))
                _LOGGER.debug("No reply (%s), retry %d", err, self._failed_pings)
                if self.last_update_success and self.data:
                    return self.data
            else:
                self._failed_pings = 0
                self._set_online(False)
            raise UpdateFailed(str(err)) from err
        except HubAuthError as err:
            self._set_online(True)
            self.config_entry.async_start_reauth(self.hass)
            raise UpdateFailed(str(err)) from err
        except HubError as err:
            self._set_online(True)
            if isinstance(err, HubBusyError) and self.last_update_success and self.data:
                return self.data
            raise UpdateFailed(str(err)) from err
        if info.mac != self.config_entry.unique_id:
            self._set_online(False)
            raise UpdateFailed(f"A different hub ({info.mac}) uses this address")
        self._next_full_check = time.monotonic() + FULL_CHECK_INTERVAL.total_seconds()
        async_save_security(self.hass, self.config_entry, self.hub)
        self._set_online(True)
        if info != self.data:
            self.data = info
            self.async_register_device()
        return info

    async def async_send(self, command: Awaitable[None]) -> None:
        try:
            await command
        except HubAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except HubError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err
