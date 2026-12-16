"""Diagnósticos (com dados sensíveis ocultados)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from .coordinator import PetsnowyConfigEntry

TO_REDACT = {CONF_EMAIL, CONF_PASSWORD, "local_key", "uuid"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PetsnowyConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "last_update_success": coordinator.last_update_success,
        "devices": [
            async_redact_data(d.as_dict(), TO_REDACT)
            for d in (coordinator.data or {}).values()
        ],
    }
