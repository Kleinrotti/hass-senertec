"""Tests for the Senertec sensors."""

from unittest.mock import MagicMock

import pytest
from homeassistant.components.sensor import (
    ATTR_STATE_CLASS,
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_FRIENDLY_NAME,
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.senertec.const import DOMAIN

from .conftest import SERIAL_1, setup_integration

DEVICE_NAME = f"eLecta Ace 300 GenC - {SERIAL_1}"


@pytest.mark.parametrize(
    ("datapoint", "state", "unit", "device_class", "state_class"),
    [
        ("mm014", "45.5", "°C", SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT),
        ("bm001", "1234", "h", SensorDeviceClass.DURATION, SensorStateClass.TOTAL_INCREASING),
        ("mm050", "800", "W", SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
        ("mm051", "50", "%", None, SensorStateClass.MEASUREMENT),
        ("mm052", "3000", "rpm", None, SensorStateClass.MEASUREMENT),
        ("mm053", "300", "L", SensorDeviceClass.VOLUME_STORAGE, SensorStateClass.MEASUREMENT),
        ("mm054", "Betrieb", None, None, None),
    ],
)
async def test_sensor_values(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    datapoint: str,
    state: str,
    unit: str | None,
    device_class: SensorDeviceClass | None,
    state_class: SensorStateClass | None,
) -> None:
    """Test state, normalized unit and classes of the sensors."""
    await setup_integration(hass, mock_config_entry)
    sensor = hass.states.get(f"sensor.{SERIAL_1}_{datapoint}")
    assert sensor is not None
    assert sensor.state == state
    assert sensor.attributes.get(ATTR_UNIT_OF_MEASUREMENT) == unit
    assert sensor.attributes.get(ATTR_DEVICE_CLASS) == device_class
    assert sensor.attributes.get(ATTR_STATE_CLASS) == state_class


async def test_sensor_naming_and_device(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Test entity ids, unique ids, names and the device."""
    await setup_integration(hass, mock_config_entry)

    entity_id = f"sensor.{SERIAL_1}_mm014"
    entry = entity_registry.async_get(entity_id)
    assert entry.unique_id == entity_id
    state = hass.states.get(entity_id)
    assert state.attributes[ATTR_FRIENDLY_NAME] == f"{DEVICE_NAME} Vorlauftemperatur"

    device = device_registry.async_get(entry.device_id)
    assert device.identifiers == {(DOMAIN, SERIAL_1)}
    assert device.name == DEVICE_NAME
    assert device.manufacturer == "Senertec"
    assert device.model == "eLecta Ace 300 GenC"
    assert device.model_id == "dachs08"
    assert device.serial_number == SERIAL_1

    # Only the selected device gets entities: 7 datapoints + error sensor
    entries = er.async_entries_for_config_entry(
        entity_registry, mock_config_entry.entry_id
    )
    assert len(entries) == len(mock_client.values[SERIAL_1]) + 1


async def test_sensor_unavailable_when_datapoint_missing(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test that a sensor is unavailable if its value did not arrive."""
    await setup_integration(hass, mock_config_entry)
    entity_id = f"sensor.{SERIAL_1}_mm014"

    mock_client.values[SERIAL_1] = mock_client.values[SERIAL_1][1:]
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state.state == STATE_UNAVAILABLE
    # Name and unit are kept while unavailable
    assert state.attributes[ATTR_FRIENDLY_NAME] == f"{DEVICE_NAME} Vorlauftemperatur"
    assert hass.states.get(f"sensor.{SERIAL_1}_bm001").state == "1234"


async def test_sensors_unavailable_when_update_fails(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test that all sensors are unavailable if the portal is not reachable."""
    await setup_integration(hass, mock_config_entry)

    mock_client.init.return_value = False
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(f"sensor.{SERIAL_1}_mm014").state == STATE_UNAVAILABLE
    assert hass.states.get(f"sensor.{SERIAL_1}_errors").state == STATE_UNAVAILABLE


async def test_error_sensor(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test the error sensor."""
    await setup_integration(hass, mock_config_entry)
    entity_id = f"sensor.{SERIAL_1}_errors"

    state = hass.states.get(entity_id)
    assert state.state == "E1,E2"
    assert state.attributes[ATTR_FRIENDLY_NAME] == f"{DEVICE_NAME} Current errors"
    assert state.attributes["translation"] == "E1: Fehler E1\nE2: Fehler E2\n"
    assert state.attributes["category"] == "E1: Warnung\nE2: Warnung\n"
    assert state.attributes["timestamp"] == (
        "E1: 2026-01-01 12:00:00\nE2: 2026-01-01 12:00:00\n"
    )
    assert state.attributes["board"] == "E1: Board\nE2: Board\n"
    entry = entity_registry.async_get(entity_id)
    assert entry.entity_category == "diagnostic"
    assert entry.translation_key == "current_errors"

    # No errors: empty state
    mock_client.getErrors.side_effect = None
    mock_client.getErrors.return_value = []
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == ""
