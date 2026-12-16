"""Estado online (segundo a cloud) de cada dispositivo."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PetsnowyConfigEntry, PetsnowyCoordinator
from .entity import PetsnowyEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PetsnowyConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        new = [d for d in (coordinator.data or {}) if d not in known]
        known.update(new)
        async_add_entities(PetsnowyOnline(coordinator, d) for d in new)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


class PetsnowyOnline(PetsnowyEntity, BinarySensorEntity):
    _attr_translation_key = "cloud_online"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: PetsnowyCoordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "cloud_online")

    @property
    def is_on(self) -> bool | None:
        dev = self.record
        return dev.online if dev else None
