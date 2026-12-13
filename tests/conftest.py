"""Fixtures for the Senertec integration tests."""

from collections.abc import Generator, Iterable
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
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


def deprecation_messages(messages: Iterable[str]) -> list[str]:
    """Return the messages in which Home Assistant reports outdated API usage."""
    return [
        message
        for message in messages
        if "Detected that custom integration 'senertec'" in message
        or ("deprecated" in message and "senertec" in message)
    ]


@pytest.fixture(autouse=True)
def fail_on_deprecated_api(caplog: pytest.LogCaptureFixture) -> Generator[None]:
    """Fail every test in which the integration uses a deprecated API.

    Home Assistant only logs this for custom integrations. It logs each place
    once per run, so only the first test that reaches it fails.
    """
    yield
    records = [*caplog.get_records("setup"), *caplog.get_records("call")]
    found = deprecation_messages(record.getMessage() for record in records)
    assert not found, "\n".join(found)


def make_units() -> list[MagicMock]:
    """Return two mocked energy units as returned by getUnits."""
    units = []
    for serial in (SERIAL_1, SERIAL_2):
        unit = MagicMock()
        unit.serial = serial
        unit.model = "eLecta Ace 300 GenC"
        unit.productGroup = "dachs08"
        unit.itemNumber = "4711"
        unit.online = True
        unit.connected = True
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


def make_value(
    serial: str, datapoint: str, name: str, value, unit: str
) -> SimpleNamespace:
    """Return a sensor value as the websocket delivers it."""
    return SimpleNamespace(
        deviceSerial=serial,
        sourceDatapoint=datapoint,
        friendlyDataName=name,
        boardName="Board",
        dataValue=value,
        dataUnit=unit,
    )


def default_values() -> dict[str, list[SimpleNamespace]]:
    """Return the sensor values the mocked portal sends per device."""
    return {
        SERIAL_1: [
            make_value(SERIAL_1, "MM014", "Vorlauftemperatur", 45.5, "°C"),
            make_value(SERIAL_1, "BM001", "Betriebsstunden", 1234, "Hours"),
            make_value(SERIAL_1, "MM050", "Elektrische Leistung", 800, "W"),
            make_value(SERIAL_1, "MM051", "Modulation", 50, "%"),
            make_value(SERIAL_1, "MM052", "Drehzahl", 3000, "Rpm"),
            make_value(SERIAL_1, "MM053", "Speicher", 300, "l"),
            make_value(SERIAL_1, "MM054", "Status", "Betrieb", ""),
        ],
        SERIAL_2: [make_value(SERIAL_2, "MM014", "Vorlauftemperatur", 50, "°C")],
    }


def default_errors() -> list[SimpleNamespace]:
    """Return the errors the mocked portal reports for a device."""
    return [
        SimpleNamespace(
            code=code,
            errorTranslation=f"Fehler {code}",
            errorCategory="Warnung",
            boardName="Board",
            counter=1,
            currentError=True,
            timestamp=datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
        )
        for code in ("E1", "E2")
    ]


@pytest.fixture
def mock_client() -> Generator[MagicMock]:
    """Mock the Senertec client used by the coordinator.

    request() feeds client.values of the connected device into the websocket
    callback, like the real portal does. Tests change client.values to
    simulate other data.
    """
    with (
        patch("custom_components.senertec.coordinator.senertec") as client_class,
        patch("custom_components.senertec.coordinator.time.sleep"),
    ):
        client = client_class.return_value
        client.values = default_values()
        client.connected_serial = None
        client.init.return_value = True
        client.getUnits.side_effect = make_units
        client.getErrors.side_effect = default_errors

        def connect(serial: str) -> bool:
            client.connected_serial = serial
            return True

        def request(items) -> int:
            values = client.values.get(client.connected_serial, [])
            for value in values:
                client.messagecallback(value)
            return len(values)

        client.connectUnit.side_effect = connect
        client.request.side_effect = request
        yield client


async def setup_integration(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set up the integration with the given entry."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
