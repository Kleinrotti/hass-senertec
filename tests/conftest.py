"""Fixtures for the Senertec integration tests."""

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.helpers.selector import SelectOptionDict
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.senertec.const import DEVICES, DOMAIN, SELECTED_DEVICES

EMAIL = "user@example.com"
PASSWORD = "secret"
SERIAL_1 = "311000001"
SERIAL_2 = "311000002"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading the custom integration in all tests."""
    return


def make_units() -> list[MagicMock]:
    """Return two mocked energy units as returned by getUnits."""
    units = []
    for serial in (SERIAL_1, SERIAL_2):
        unit = MagicMock()
        unit.serial = serial
        unit.model = "eLecta Ace 300 GenC"
        unit.productGroup = "dachs08"
        units.append(unit)
    return units


def device_options(*serials: str) -> list[SelectOptionDict]:
    """Return the device options the config flow builds for the given serials."""
    return [
        SelectOptionDict(
            label=f"eLecta Ace 300 GenC (S/N: {serial}, Type: dachs08)", value=serial
        )
        for serial in serials
    ]


@pytest.fixture
def mock_senertec() -> Generator[MagicMock]:
    """Mock the Senertec client used by the config flow."""
    with patch(
        "custom_components.senertec.config_flow.senertec", autospec=True
    ) as client_class:
        client = client_class.return_value
        client.init.return_value = True
        client.getUnits.return_value = make_units()
        yield client


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Prevent the integration from being set up for real."""
    with patch(
        "custom_components.senertec.async_setup_entry", return_value=True
    ) as setup_entry:
        yield setup_entry


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return an existing config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=f"Senertec - {EMAIL}",
        unique_id=EMAIL,
        data={
            CONF_EMAIL: EMAIL,
            CONF_PASSWORD: PASSWORD,
            DEVICES: device_options(SERIAL_1, SERIAL_2),
            SELECTED_DEVICES: [SERIAL_1],
        },
    )
