"""Tests for setup, unload, services and device cleanup."""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.senertec import (
    _loadProductGroups,
    async_remove_config_entry_device,
)
from custom_components.senertec.const import (
    DOMAIN,
    PRODUCTGROUPSPATH,
    SENERTEC_DUMP_SERVICE,
    SENERTEC_POLL_SERVICE,
)

from .conftest import SERIAL_1, SERIAL_2, setup_integration


def _device_serials(
    device_registry: dr.DeviceRegistry, entry: MockConfigEntry
) -> set[str]:
    """Return the serials of all devices of the entry."""
    return {
        serial
        for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id)
        for domain, serial in device.identifiers
        if domain == DOMAIN
    }


async def test_setup_and_unload(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test that the entry can be set up and unloaded."""
    await setup_integration(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.LOADED
    # Only the selected device is connected
    mock_client.connectUnit.assert_called_once_with(SERIAL_1)

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED


async def test_poll_service(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test that the poll action fetches new data."""
    await setup_integration(hass, mock_config_entry)
    assert hass.states.get(f"sensor.{SERIAL_1}_mm014").state == "45.5"

    mock_client.values[SERIAL_1][0].dataValue = 60
    await hass.services.async_call(DOMAIN, SENERTEC_POLL_SERVICE, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(f"sensor.{SERIAL_1}_mm014").state == "60"


async def test_dump_service(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test that the dump action returns all datapoints."""
    await setup_integration(hass, mock_config_entry)
    response = await hass.services.async_call(
        DOMAIN, SENERTEC_DUMP_SERVICE, {"wait": 5}, blocking=True, return_response=True
    )
    mock_client.request.assert_called_with(None)
    device = response["devices"][SERIAL_1]
    assert device["model"] == "eLecta Ace 300 GenC"
    assert device["product_group"] == "dachs08"
    assert len(device["datapoints"]) == len(mock_client.values[SERIAL_1])
    assert device["datapoints"][0] == {
        "datapoint": "MM014",
        "name": "Vorlauftemperatur",
        "board": "Board",
        "value": 45.5,
        "unit": "°C",
    }
    # The dump does not touch the sensor data
    assert hass.states.get(f"sensor.{SERIAL_1}_mm014").state == "45.5"


@pytest.mark.parametrize("service", [SENERTEC_POLL_SERVICE, SENERTEC_DUMP_SERVICE])
async def test_services_without_loaded_entry(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    service: str,
) -> None:
    """Test that the actions raise if no entry is loaded."""
    await setup_integration(hass, mock_config_entry)
    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            service,
            blocking=True,
            return_response=service == SENERTEC_DUMP_SERVICE,
        )
    assert err.value.translation_key == "no_loaded_entry"


async def test_unselected_devices_are_removed(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Test that a device deselected via reconfigure is removed on setup."""
    mock_config_entry.add_to_hass(hass)
    device_registry.async_get_or_create(
        config_entry_id=mock_config_entry.entry_id,
        identifiers={(DOMAIN, SERIAL_2)},
    )
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert _device_serials(device_registry, mock_config_entry) == {SERIAL_1}


async def test_remove_config_entry_device(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Test that only devices no longer provided can be removed manually."""
    await setup_integration(hass, mock_config_entry)
    [active] = dr.async_entries_for_config_entry(
        device_registry, mock_config_entry.entry_id
    )
    gone = device_registry.async_get_or_create(
        config_entry_id=mock_config_entry.entry_id,
        identifiers={(DOMAIN, "999999999")},
    )

    assert not await async_remove_config_entry_device(hass, mock_config_entry, active)
    assert await async_remove_config_entry_device(hass, mock_config_entry, gone)


def test_load_product_groups_without_override(tmp_path: Path) -> None:
    """Test that the shipped file is used if there is no override."""
    shipped = json.loads(PRODUCTGROUPSPATH.read_text(encoding="utf-8"))
    assert _loadProductGroups(str(tmp_path / "missing.json")) == shipped


def test_load_product_groups_with_override(tmp_path: Path) -> None:
    """Test that the override replaces single groups and keeps the others."""
    shipped = json.loads(PRODUCTGROUPSPATH.read_text(encoding="utf-8"))
    override = tmp_path / "override.json"
    override.write_text(json.dumps({"dachs08": ["MM014"], "newgroup": ["BM001"]}))

    groups = _loadProductGroups(str(override))
    assert groups["dachs08"] == ["MM014"]
    assert groups["newgroup"] == ["BM001"]
    for key in shipped.keys() - {"dachs08"}:
        assert groups[key] == shipped[key]


def test_load_product_groups_with_broken_override(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Test that a broken override file is ignored with a warning."""
    shipped = json.loads(PRODUCTGROUPSPATH.read_text(encoding="utf-8"))
    override = tmp_path / "override.json"
    override.write_text("{ not json")

    assert _loadProductGroups(str(override)) == shipped
    assert "Failed to load productGroups override" in caplog.text
