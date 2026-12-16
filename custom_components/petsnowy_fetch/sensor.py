"""Sensores de diagnóstico: Device ID, IP local, protocolo.

A Local Key NÃO é exposta como entidade de propósito: o estado das entidades
fica gravado no histórico/base de dados do HA. Para a ver, usa a ação
`petsnowy_fetch.get_devices` (Ferramentas de programador → Ações).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import DeviceRecord
from .const import PROTOCOL_VERSION
from .coordinator import PetsnowyConfigEntry, PetsnowyCoordinator
from .entity import PetsnowyEntity


@dataclass(frozen=True, kw_only=True)
class PetsnowySensorDescription(SensorEntityDescription):
    value_fn: Callable[[DeviceRecord], str | None]


SENSORS: tuple[PetsnowySensorDescription, ...] = (
    PetsnowySensorDescription(
        key="device_id",
        translation_key="device_id",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.device_id,
    ),
    PetsnowySensorDescription(
        key="local_ip",
        translation_key="local_ip",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.local_ip,
    ),
    PetsnowySensorDescription(
        key="protocol",
        translation_key="protocol",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: PROTOCOL_VERSION,
    ),
)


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
        async_add_entities(
            PetsnowySensor(coordinator, device_id, desc)
            for device_id in new
            for desc in SENSORS
        )

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


class PetsnowySensor(PetsnowyEntity, SensorEntity):
    entity_description: PetsnowySensorDescription

    def __init__(
        self,
        coordinator: PetsnowyCoordinator,
        device_id: str,
        description: PetsnowySensorDescription,
    ) -> None:
        super().__init__(coordinator, device_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> str | None:
        dev = self.record
        return self.entity_description.value_fn(dev) if dev else None
