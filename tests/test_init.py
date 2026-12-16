"""Testes da integração HA com o cliente simulado."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.petsnowy_fetch.api import DeviceRecord, PetsnowyAuthError
from custom_components.petsnowy_fetch.const import (
    CONF_COUNTRY_CODE, CONF_LAN_DISCOVERY, DOMAIN, EVENT_LOCAL_KEY_CHANGED,
)

DEV = DeviceRecord(device_id="bf1234567890abcdef", local_key="k3y", name="Snow+", online=True, local_ip="192.168.1.50")
DATA = {CONF_EMAIL: "x@y.pt", CONF_PASSWORD: "pw", CONF_COUNTRY_CODE: "351"}
CLIENT = "custom_components.petsnowy_fetch.api.PetsnowyClient"


@pytest.fixture
def mock_client():
    with patch(f"{CLIENT}.async_login", AsyncMock()) as login, \
         patch(f"{CLIENT}.async_get_devices", AsyncMock(return_value=[DEV])) as get, \
         patch("custom_components.petsnowy_fetch.coordinator.async_discover_lan_ips", AsyncMock(return_value={})):
        yield login, get


async def test_config_flow(hass, mock_client):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] is FlowResultType.FORM
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {CONF_EMAIL: " X@y.pt", CONF_PASSWORD: "pw", CONF_COUNTRY_CODE: "+351"})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert r["data"] == {CONF_EMAIL: "X@y.pt", CONF_PASSWORD: "pw", CONF_COUNTRY_CODE: "351"}
    assert r["result"].unique_id == "x@y.pt"


async def test_config_flow_invalid_auth(hass, mock_client):
    mock_client[0].side_effect = PetsnowyAuthError("x")
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], DATA)
    assert r["errors"] == {"base": "invalid_auth"}


async def test_setup_entities_service_and_key_change(hass, mock_client):
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id="x@y.pt", options={CONF_LAN_DISCOVERY: True})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.snow_device_id").state == DEV.device_id
    assert hass.states.get("sensor.snow_local_ip").state == "192.168.1.50"
    assert hass.states.get("binary_sensor.snow_cloud_online").state == "on"
    # Local Key nunca aparece em estados
    assert all("k3y" not in s.state and "k3y" not in str(s.attributes) for s in hass.states.async_all())

    resp = await hass.services.async_call(DOMAIN, "get_devices", {}, blocking=True, return_response=True)
    assert resp["devices"][0]["local_key"] == "k3y"
    assert resp["devices"][0]["protocol"] == "3.3"

    events = []
    hass.bus.async_listen(EVENT_LOCAL_KEY_CHANGED, lambda e: events.append(e))
    mock_client[1].return_value = [DeviceRecord(device_id=DEV.device_id, local_key="nova", name="Snow+", online=False)]
    await hass.services.async_call("button", "press", {"entity_id": "button.snow_refresh_from_cloud"}, blocking=True)
    await hass.async_block_till_done()
    assert len(events) == 1 and "nova" not in str(events[0].data)
    # IP mantém-se (memorizado) mesmo sem nova descoberta
    assert hass.states.get("sensor.snow_local_ip").state == "192.168.1.50"
    assert hass.states.get("binary_sensor.snow_cloud_online").state == "off"

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_auth_failure_starts_reauth(hass, mock_client):
    mock_client[0].side_effect = PetsnowyAuthError("x")
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id="x@y.pt")
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)
