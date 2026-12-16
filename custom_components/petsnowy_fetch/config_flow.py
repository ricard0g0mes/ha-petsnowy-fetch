"""Config flow: email + password + indicativo do país."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    PetsnowyAuthError,
    PetsnowyClient,
    PetsnowyConnectionError,
    PetsnowyError,
)
from .const import (
    CONF_COUNTRY_CODE,
    CONF_LAN_DISCOVERY,
    CONF_SCAN_INTERVAL_HOURS,
    DEFAULT_COUNTRY_CODE,
    DEFAULT_LAN_DISCOVERY,
    DEFAULT_SCAN_INTERVAL_HOURS,
    DOMAIN,
    MAX_SCAN_INTERVAL_HOURS,
    MIN_SCAN_INTERVAL_HOURS,
)
from .coordinator import PetsnowyConfigEntry

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _user_schema(email: str = "", country: str = DEFAULT_COUNTRY_CODE) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_EMAIL, default=email): TextSelector(
                TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
            ),
            vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
            vol.Required(CONF_COUNTRY_CODE, default=country): str,
        }
    )


class PetsnowyConfigFlow(ConfigFlow, domain=DOMAIN):
    """Fluxo de configuração."""

    VERSION = 1

    async def _validate(
        self, email: str, password: str, country: str
    ) -> tuple[dict[str, str], int]:
        """Faz login e conta os dispositivos. Devolve (erros, n.º dispositivos)."""
        client = PetsnowyClient(
            async_get_clientsession(self.hass), email, password, country
        )
        try:
            await client.async_login()
            devices = await client.async_get_devices()
        except PetsnowyAuthError:
            return {"base": "invalid_auth"}, 0
        except PetsnowyConnectionError:
            return {"base": "cannot_connect"}, 0
        except PetsnowyError as err:
            _LOGGER.warning("Login PetSnowy falhou: %s", err)
            return {"base": "login_failed"}, 0
        except Exception:
            _LOGGER.exception("Erro inesperado no login PetSnowy")
            return {"base": "unknown"}, 0
        return {}, len(devices)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            country = str(user_input[CONF_COUNTRY_CODE]).strip().lstrip("+")
            await self.async_set_unique_id(email.lower())
            self._abort_if_unique_id_configured()

            errors, _count = await self._validate(
                email, user_input[CONF_PASSWORD], country
            )
            if not errors:
                return self.async_create_entry(
                    title=email,
                    data={
                        CONF_EMAIL: email,
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        CONF_COUNTRY_CODE: country,
                    },
                )
            return self.async_show_form(
                step_id="user",
                data_schema=_user_schema(email, country),
                errors=errors,
            )

        return self.async_show_form(
            step_id="user", data_schema=_user_schema(), errors=errors
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors, _ = await self._validate(
                entry.data[CONF_EMAIL],
                user_input[CONF_PASSWORD],
                entry.data.get(CONF_COUNTRY_CODE, DEFAULT_COUNTRY_CODE),
            )
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR}),
            description_placeholders={"email": entry.data[CONF_EMAIL]},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: PetsnowyConfigEntry) -> OptionsFlow:
        return PetsnowyOptionsFlow()


class PetsnowyOptionsFlow(OptionsFlow):
    """Opções: intervalo de atualização e descoberta LAN."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            user_input[CONF_SCAN_INTERVAL_HOURS] = int(
                user_input[CONF_SCAN_INTERVAL_HOURS]
            )
            return self.async_create_entry(data=user_input)

        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL_HOURS,
                    default=opts.get(
                        CONF_SCAN_INTERVAL_HOURS, DEFAULT_SCAN_INTERVAL_HOURS
                    ),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL_HOURS,
                        max=MAX_SCAN_INTERVAL_HOURS,
                        step=1,
                        unit_of_measurement="h",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_LAN_DISCOVERY,
                    default=opts.get(CONF_LAN_DISCOVERY, DEFAULT_LAN_DISCOVERY),
                ): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
