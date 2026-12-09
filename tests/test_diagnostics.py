"""Tests for the Senertec diagnostics."""

import json
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.senertec.diagnostics import async_get_config_entry_diagnostics

from .conftest import EMAIL, PASSWORD, SERIAL_1, SERIAL_2, setup_integration


async def test_diagnostics(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test the diagnostics content and that sensitive data is removed."""
    await setup_integration(hass, mock_config_entry)
    diagnostics = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    # Must be serializable for the download
    dumped = json.dumps(diagnostics)
    for secret in (EMAIL, PASSWORD, SERIAL_1, SERIAL_2):
        assert secret not in dumped

    assert diagnostics["entry"]["selected_device_count"] == 1
    assert diagnostics["coordinator"]["last_update_success"] is True
    assert diagnostics["coordinator"]["last_exception"] is None

    [device] = diagnostics["devices"]
    assert device["device"] == "device_1"
    assert device["model"] == "eLecta Ace 300 GenC"
    assert device["product_group"] == "dachs08"
    assert device["item_number"] == "4711"
    assert device["online"] is True
    assert len(device["sensors"]) == len(mock_client.values[SERIAL_1])
    assert device["sensors"][0] == {
        "datapoint": "MM014",
        "name": "Vorlauftemperatur",
        "board": "Board",
        "value": 45.5,
        "unit": "°C",
    }
    assert device["errors"][0]["code"] == "E1"
    assert device["errors"][0]["timestamp"] == "2026-01-01T12:00:00+00:00"


async def test_diagnostics_after_failed_update(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test that the last error is part of the diagnostics."""
    await setup_integration(hass, mock_config_entry)
    mock_client.init.return_value = False
    await mock_config_entry.runtime_data.async_refresh()

    diagnostics = await async_get_config_entry_diagnostics(hass, mock_config_entry)
    assert diagnostics["coordinator"]["last_update_success"] is False
    assert "UpdateFailed" in diagnostics["coordinator"]["last_exception"]
