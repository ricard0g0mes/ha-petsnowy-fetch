"""Entidade base: um dispositivo HA por dispositivo PetSnowy."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import DeviceRecord
from .const import DOMAIN
from .coordinator import PetsnowyCoordinator


class PetsnowyEntity(CoordinatorEntity[PetsnowyCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: PetsnowyCoordinator, device_id: str, key: str) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        self._attr_unique_id = f"{device_id}_{key}"
        dev = self.record
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=(dev.name if dev and dev.name else f"PetSnowy {device_id[-6:]}"),
            manufacturer="PetSnowy",
            model=(dev.product_id if dev else None),
            serial_number=device_id,
        )

    @property
    def record(self) -> DeviceRecord | None:
        return (self.coordinator.data or {}).get(self._device_id)

    @property
    def available(self) -> bool:
        return super().available and self.record is not None
