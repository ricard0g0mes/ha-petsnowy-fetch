"""Botão para atualizar agora (login + listagem + descoberta LAN)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
        async_add_entities(PetsnowyRefreshButton(coordinator, d) for d in new)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


class PetsnowyRefreshButton(PetsnowyEntity, ButtonEntity):
    _attr_translation_key = "refresh"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: PetsnowyCoordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "refresh")

    async def async_press(self) -> None:
        await self.coordinator.async_request_refresh()
