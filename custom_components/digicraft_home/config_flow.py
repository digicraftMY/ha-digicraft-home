from __future__ import annotations

from collections.abc import Mapping
import logging
import re
import secrets
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import CONF_HOST
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from homeassistant.util import dt as dt_util

from .api import (
    DigicraftHub,
    HubAuthError,
    HubBusyError,
    HubError,
    SecurityLevel,
    default_key,
    is_key_valid,
    normalize_mac,
)
from .const import (
    CONF_KEY,
    CONF_LEVEL,
    CONF_TERMS,
    CONF_TERMS_ACCEPTED_AT,
    CONF_TERMS_VERSION,
    CONF_UNDERSTOOD,
    DOMAIN,
    TERMS_URL,
    TERMS_VERSION,
)
from .coordinator import async_save_security
from .discovery import DiscoveredHub, async_discover

_LOGGER = logging.getLogger(__name__)

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
LEVELS = SelectSelector(
    SelectSelectorConfig(
        options=["3", "2", "1"],
        mode=SelectSelectorMode.LIST,
        translation_key=CONF_LEVEL,
    )
)


def _clean_host(value: str) -> str | None:
    host = re.sub(r"^http://", "", value.strip(), flags=re.IGNORECASE).split("/")[0]
    return host.lower() if re.fullmatch(r"[A-Za-z0-9.-]{1,253}(:\d{1,5})?", host) else None


class DigicraftConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._found: dict[str, DiscoveredHub] = {}
        self._host = ""
        self._mac = ""
        self._hub: DigicraftHub | None = None
        self._new_key: str | None = None
        self._acceptance: dict[str, str] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=["discover", "manual"])

    async def async_step_discover(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            hub = self._found[user_input["hub"]]
            return await self._async_use_discovered(hub.mac, hub.host)

        configured = self._async_current_ids()
        self._found = {
            hub.mac: hub
            for hub in await async_discover(self.hass)
            if hub.mac not in configured
        }
        if not self._found:
            return await self.async_step_not_found()
        options = [
            SelectOptionDict(value=hub.mac, label=f"{hub.mac[-6:]} ({hub.host})")
            for hub in self._found.values()
        ]
        return self.async_show_form(
            step_id="discover",
            data_schema=vol.Schema(
                {
                    vol.Required("hub", default=options[0]["value"]): SelectSelector(
                        SelectSelectorConfig(options=options, mode=SelectSelectorMode.LIST)
                    )
                }
            ),
        )

    async def async_step_not_found(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="not_found", menu_options=["discover", "manual"]
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = _clean_host(user_input[CONF_HOST])
            key = user_input.get(CONF_KEY, "").strip()
            if host is None:
                errors[CONF_HOST] = "invalid_host"
            else:
                if not key and (mac := await self._async_find_mac(host)):
                    key = default_key(mac)
                if not key:
                    errors[CONF_KEY] = "default_key_unknown"
                elif not (errors := await self._async_connect(host, key)):
                    return await self._async_connected()
        return self.async_show_form(
            step_id="manual",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {vol.Required(CONF_HOST): str, vol.Optional(CONF_KEY): PASSWORD}
                ),
                user_input,
            ),
            errors=errors,
        )

    async def _async_find_mac(self, host: str) -> str | None:
        for hub in await async_discover(self.hass):
            if host in (hub.host, hub.hostname):
                return hub.mac
        return None

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        mac = normalize_mac(discovery_info.properties.get("mac") or "")
        host = next(
            (str(ip) for ip in discovery_info.ip_addresses if ip.version == 4), None
        )
        if mac is None or host is None:
            return self.async_abort(reason="invalid_discovery")
        await self.async_set_unique_id(mac)
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        self._mac = mac
        self._host = host
        self.context["title_placeholders"] = {"name": mac[-6:]}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return await self._async_use_discovered(self._mac, self._host)
        self._set_confirm_only()
        return self.async_show_form(
            step_id="discovery_confirm", description_placeholders=self._placeholders()
        )

    async def _async_use_discovered(self, mac: str, host: str) -> ConfigFlowResult:
        self._mac = mac
        self._host = host
        await self.async_set_unique_id(mac, raise_on_progress=False)
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        errors = await self._async_connect(host, default_key(mac))
        if not errors:
            return await self._async_connected()
        if "base" in errors:
            return self._show_key_form(errors)
        return self._show_key_form({})

    async def async_step_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input.get(CONF_KEY, "").strip() or default_key(self._mac)
            errors = await self._async_connect(self._host, key)
            if not errors:
                return await self._async_connected()
        return self._show_key_form(errors)

    def _show_key_form(self, errors: dict[str, str]) -> ConfigFlowResult:
        return self.async_show_form(
            step_id="key",
            data_schema=vol.Schema({vol.Optional(CONF_KEY): PASSWORD}),
            errors=errors,
            description_placeholders=self._placeholders(),
        )

    def _placeholders(self) -> dict[str, str]:
        return {"name": self._mac[-6:], "host": self._host}

    async def _async_connect(self, host: str, key: str) -> dict[str, str]:
        if not is_key_valid(key):
            return {CONF_KEY: "invalid_key"}
        hub = DigicraftHub(async_get_clientsession(self.hass), host, key)
        try:
            await hub.detect_level()
            info = await hub.get_info()
        except HubAuthError:
            return {CONF_KEY: "invalid_auth"}
        except HubBusyError:
            return {"base": "busy"}
        except HubError as err:
            _LOGGER.debug("Could not connect to %s: %s", host, err)
            return {"base": "cannot_connect"}
        self._hub = hub
        self._host = host
        self._mac = info.mac
        return {}

    async def _async_connected(self) -> ConfigFlowResult:
        assert self._hub
        await self.async_set_unique_id(self._mac, raise_on_progress=False)
        if self._existing_entry():
            self._abort_if_unique_id_mismatch(reason="wrong_device")
        else:
            self._abort_if_unique_id_configured(updates={CONF_HOST: self._host})
            return await self.async_step_safety()
        return await self._async_security_settings()

    async def async_step_safety(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = {
                field: "not_accepted"
                for field in (CONF_UNDERSTOOD, CONF_TERMS)
                if not user_input[field]
            }
            if not errors:
                self._acceptance = {
                    CONF_TERMS_VERSION: TERMS_VERSION,
                    CONF_TERMS_ACCEPTED_AT: dt_util.utcnow().isoformat(timespec="seconds"),
                }
                return await self._async_security_settings()
        return self.async_show_form(
            step_id="safety",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_UNDERSTOOD, default=False): BooleanSelector(),
                        vol.Required(CONF_TERMS, default=False): BooleanSelector(),
                    }
                ),
                user_input,
            ),
            errors=errors,
            description_placeholders={"terms_url": TERMS_URL},
        )

    async def _async_security_settings(self) -> ConfigFlowResult:
        assert self._hub
        entry = self._existing_entry()
        if self._hub.key == default_key(self._mac):
            return await self.async_step_default_key()
        if entry and self._hub.level == entry.data[CONF_LEVEL]:
            return self._finish()
        return await self.async_step_security_level()

    async def async_step_default_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="default_key", menu_options=["new_key", "keep_default"]
        )

    async def async_step_keep_default(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        self._new_key = None
        return await self.async_step_security_level()

    async def async_step_new_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        only_key = self._hub is None
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input[CONF_KEY].strip()
            hub = self._hub or self._entry_hub()
            if not is_key_valid(key):
                errors[CONF_KEY] = "invalid_key"
            elif key == default_key(self._mac):
                errors[CONF_KEY] = "is_default_key"
            elif not only_key:
                self._new_key = key
                return await self.async_step_security_level()
            elif not (errors := await self._async_apply(hub, hub.level, key)):
                self._hub = hub
                return self._finish()
        return self.async_show_form(
            step_id="new_key",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_KEY): str}),
                user_input or {CONF_KEY: secrets.token_urlsafe(24)},
            ),
            errors=errors,
        )

    async def async_step_security_level(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            hub = self._hub or self._entry_hub()
            level = SecurityLevel(int(user_input[CONF_LEVEL]))
            errors = await self._async_apply(hub, level, self._new_key)
            if not errors:
                self._hub = hub
                return self._finish()
        return self.async_show_form(
            step_id="security_level",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_LEVEL, default="3"): LEVELS}), user_input
            ),
            errors=errors,
        )

    async def _async_apply(
        self, hub: DigicraftHub, level: SecurityLevel, new_key: str | None
    ) -> dict[str, str]:
        try:
            await hub.apply_security(level, new_key)
        except HubBusyError:
            return {"base": "busy"}
        except HubError as err:
            _LOGGER.warning("Could not change the security settings: %s", err)
            return {"base": "apply_failed"}
        finally:
            if entry := self._existing_entry():
                async_save_security(self.hass, entry, hub)
        return {}

    def _finish(self) -> ConfigFlowResult:
        assert self._hub
        data = {
            CONF_HOST: self._hub.host,
            CONF_KEY: self._hub.key,
            CONF_LEVEL: int(self._hub.level),
        }
        if entry := self._existing_entry():
            return self.async_update_reload_and_abort(entry, data={**entry.data, **data})
        return self.async_create_entry(
            title=f"Digicraft IoTHub {self._mac[-6:]}", data={**data, **self._acceptance}
        )

    def _existing_entry(self) -> ConfigEntry | None:
        if self.source == SOURCE_REAUTH:
            return self._get_reauth_entry()
        if self.source == SOURCE_RECONFIGURE:
            return self._get_reconfigure_entry()
        return None

    def _entry_hub(self) -> DigicraftHub:
        entry = self._get_reconfigure_entry()
        self._mac = entry.unique_id or ""
        if entry.state is ConfigEntryState.LOADED:
            hub: DigicraftHub = entry.runtime_data.hub
            return hub
        return DigicraftHub(
            async_get_clientsession(self.hass),
            entry.data[CONF_HOST],
            entry.data[CONF_KEY],
            SecurityLevel(entry.data[CONF_LEVEL]),
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        self._host = entry_data[CONF_HOST]
        self._mac = self._get_reauth_entry().unique_id or ""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input.get(CONF_KEY, "").strip() or default_key(self._mac)
            errors = await self._async_connect(self._host, key)
            if not errors:
                return await self._async_connected()
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Optional(CONF_KEY): PASSWORD}),
            errors=errors,
            description_placeholders=self._placeholders(),
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="reconfigure",
            menu_options=["security_level", "new_key", "connection"],
        )

    async def async_step_connection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = _clean_host(user_input[CONF_HOST])
            key = user_input.get(CONF_KEY, "").strip() or entry.data[CONF_KEY]
            if host is None:
                errors[CONF_HOST] = "invalid_host"
            elif not (errors := await self._async_connect(host, key)):
                return await self._async_connected()
        return self.async_show_form(
            step_id="connection",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {vol.Required(CONF_HOST): str, vol.Optional(CONF_KEY): PASSWORD}
                ),
                user_input or {CONF_HOST: entry.data[CONF_HOST]},
            ),
            errors=errors,
        )
