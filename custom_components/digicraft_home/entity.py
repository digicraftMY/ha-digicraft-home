from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DigicraftCoordinator


class DigicraftEntity(CoordinatorEntity[DigicraftCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: DigicraftCoordinator, key: str) -> None:
        super().__init__(coordinator)
        mac = coordinator.config_entry.unique_id
        assert mac
        self._attr_translation_key = key
        self._attr_unique_id = f"{mac}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, mac)})
