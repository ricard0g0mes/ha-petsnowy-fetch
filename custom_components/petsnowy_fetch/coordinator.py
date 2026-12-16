"""Coordinator: login periódico + listagem de dispositivos."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    DeviceRecord,
    PetsnowyAuthError,
    PetsnowyClient,
    PetsnowyError,
)
from .const import (
    CONF_LAN_DISCOVERY,
    CONF_SCAN_INTERVAL_HOURS,
    DEFAULT_LAN_DISCOVERY,
    DEFAULT_SCAN_INTERVAL_HOURS,
    DOMAIN,
    EVENT_LOCAL_KEY_CHANGED,
)
from .discovery import async_discover_lan_ips

_LOGGER = logging.getLogger(__name__)

type PetsnowyConfigEntry = ConfigEntry[PetsnowyCoordinator]


class PetsnowyCoordinator(DataUpdateCoordinator[dict[str, DeviceRecord]]):
    """Obtém Device ID / Local Key / IP LAN de todos os dispositivos da conta."""

    config_entry: PetsnowyConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: PetsnowyConfigEntry,
        client: PetsnowyClient,
    ) -> None:
        hours = entry.options.get(CONF_SCAN_INTERVAL_HOURS, DEFAULT_SCAN_INTERVAL_HOURS)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(hours=hours),
        )
        self.client = client
        # IPs LAN já vistos: o broadcast nem sempre apanha todos à primeira.
        self._known_ips: dict[str, str] = {}

    async def _async_update_data(self) -> dict[str, DeviceRecord]:
        try:
            devices = await self._fetch()
        except PetsnowyAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except PetsnowyError as err:
            raise UpdateFailed(str(err)) from err

        if self.config_entry.options.get(CONF_LAN_DISCOVERY, DEFAULT_LAN_DISCOVERY):
            try:
                lan = await async_discover_lan_ips()
            except OSError as err:  # a descoberta é opcional
                _LOGGER.debug("Descoberta LAN falhou: %s", err)
                lan = {}
            devices = PetsnowyClient.merge_lan_ips(devices, lan)

        result: dict[str, DeviceRecord] = {}
        for dev in devices:
            if dev.local_ip:
                self._known_ips[dev.device_id] = dev.local_ip
            elif ip := self._known_ips.get(dev.device_id):
                dev = PetsnowyClient.merge_lan_ips([dev], {dev.device_id: ip})[0]
            result[dev.device_id] = dev

        self._check_key_changes(result)
        return result

    async def _fetch(self) -> list[DeviceRecord]:
        """Usa a sessão atual; se falhar, volta a fazer login uma vez."""
        if self.client.logged_in:
            try:
                return await self.client.async_get_devices()
            except PetsnowyError as err:
                _LOGGER.debug("Sessão inválida (%s); a refazer login", err)
        await self.client.async_login()
        return await self.client.async_get_devices()

    def _check_key_changes(self, new: dict[str, DeviceRecord]) -> None:
        """Avisa quando a Local Key muda (ex.: dispositivo re-emparelhado)."""
        if not self.data:
            return
        for device_id, dev in new.items():
            old = self.data.get(device_id)
            if old is None or old.local_key == dev.local_key:
                continue
            name = dev.name or device_id
            _LOGGER.warning("A Local Key de %s mudou", name)
            self.hass.bus.async_fire(
                EVENT_LOCAL_KEY_CHANGED, {"device_id": device_id, "name": name}
            )
            persistent_notification.async_create(
                self.hass,
                (
                    f"A Local Key de **{name}** (`{device_id}`) mudou na cloud "
                    "PetSnowy. Atualiza-a no LocalTuya / Tuya Local. Podes ver a "
                    f"nova chave com a ação `{DOMAIN}.get_devices`."
                ),
                title="PetSnowy: Local Key alterada",
                notification_id=f"{DOMAIN}_key_{device_id}",
            )
