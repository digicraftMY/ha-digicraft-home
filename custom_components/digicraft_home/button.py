from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import DigicraftConfigEntry, DigicraftCoordinator
from .entity import DigicraftEntity

PARALLEL_UPDATES = 0

COMMANDS = (
    ("gate", "open"),
    ("gate", "close"),
    ("gate", "stop"),
    ("gate", "open_left"),
    ("gate", "open_right"),
    ("lamp", "on"),
    ("lamp", "off"),
    ("alarm", "on"),
    ("alarm", "off"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DigicraftConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        DigicraftButton(entry.runtime_data, device, action) for device, action in COMMANDS
    )


class DigicraftButton(DigicraftEntity, ButtonEntity):
    def __init__(self, coordinator: DigicraftCoordinator, device: str, action: str) -> None:
        super().__init__(coordinator, f"{device}_{action}")
        self._device = device
        self._action = action

    async def async_press(self) -> None:
        await self.coordinator.async_send(
            self.coordinator.hub.control(self._device, self._action)
        )
