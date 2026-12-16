"""PetSnowy Device Fetch — integração Home Assistant.

Autor: Ricardo Gomes (https://ricardogomes.eu) · Licença MIT
Apoiar: https://buymeacoffee.com/ricard0g0mes

Faz login na cloud PetSnowy (Tuya OEM) e obtém Device ID, Local Key e IP LAN
dos dispositivos, para uso com LocalTuya / Tuya Local (protocolo 3.3).
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import PetsnowyClient
from .const import (
    CONF_COUNTRY_CODE,
    DEFAULT_COUNTRY_CODE,
    DOMAIN,
    SERVICE_GET_DEVICES,
)
from .coordinator import PetsnowyConfigEntry, PetsnowyCoordinator

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

ATTR_REFRESH = "refresh"
SERVICE_SCHEMA = vol.Schema({vol.Optional(ATTR_REFRESH, default=False): cv.boolean})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Regista a ação petsnowy_fetch.get_devices."""

    async def _get_devices(call: ServiceCall) -> ServiceResponse:
        entries: list[PetsnowyConfigEntry] = hass.config_entries.async_loaded_entries(
            DOMAIN
        )
        if not entries:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="no_entries"
            )
        devices: list[dict[str, Any]] = []
        for entry in entries:
            coordinator = entry.runtime_data
            if call.data[ATTR_REFRESH]:
                await coordinator.async_refresh()
            for dev in (coordinator.data or {}).values():
                devices.append({"account": entry.title, **dev.as_dict()})
        return {"devices": devices}

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_DEVICES,
        _get_devices,
        schema=SERVICE_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PetsnowyConfigEntry) -> bool:
    client = PetsnowyClient(
        async_get_clientsession(hass),
        entry.data[CONF_EMAIL],
        entry.data[CONF_PASSWORD],
        entry.data.get(CONF_COUNTRY_CODE, DEFAULT_COUNTRY_CODE),
    )
    coordinator = PetsnowyCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: PetsnowyConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: PetsnowyConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
