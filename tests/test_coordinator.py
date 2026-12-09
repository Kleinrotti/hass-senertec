"""Tests for the Senertec data update coordinator."""

from unittest.mock import MagicMock

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry
import pytest
from senertec.senertecerror import InvalidCredentialsError, LoginServerError

from custom_components.senertec.const import CONNECT_ATTEMPTS, DOMAIN

from .conftest import SERIAL_1, make_value, setup_integration


async def test_invalid_credentials_start_reauth(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test that rejected credentials start the reauth flow."""
    mock_client.login.side_effect = InvalidCredentialsError("wrong")
    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        ("login", "Login to the Senertec portal failed: server down"),
        ("init", "Initialization of the Senertec portal connection failed"),
        ("no_units", "No devices were found in the Senertec account"),
        ("connect", "Could not connect to any selected device"),
    ],
)
async def test_setup_retry_on_errors(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    failure: str,
    reason: str,
) -> None:
    """Test that portal errors lead to a setup retry with a translated reason."""
    if failure == "login":
        mock_client.login.side_effect = LoginServerError("server down")
    elif failure == "init":
        mock_client.init.return_value = False
    elif failure == "no_units":
        mock_client.getUnits.side_effect = None
        mock_client.getUnits.return_value = []
    elif failure == "connect":
        mock_client.connectUnit.side_effect = None
        mock_client.connectUnit.return_value = False
    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    assert mock_config_entry.reason == reason
    # The session is always closed
    mock_client.logout.assert_called()


async def test_connect_is_retried(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test that a failed connection is retried before giving up."""
    attempts = []

    def connect(serial: str) -> bool:
        attempts.append(serial)
        mock_client.connected_serial = serial
        return len(attempts) == CONNECT_ATTEMPTS

    mock_client.connectUnit.side_effect = connect
    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert attempts == [SERIAL_1] * CONNECT_ATTEMPTS


async def test_connect_gives_up_after_all_attempts(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test that the connection is attempted CONNECT_ATTEMPTS times."""
    mock_client.connectUnit.side_effect = None
    mock_client.connectUnit.return_value = False
    await setup_integration(hass, mock_config_entry)

    assert mock_client.connectUnit.call_count == CONNECT_ATTEMPTS


async def test_disconnect_after_request_error(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test that the device is disconnected even if requesting data fails."""
    mock_client.request.side_effect = RuntimeError("boom")
    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    mock_client.disconnectUnit.assert_called_once()
    mock_client.logout.assert_called_once()


async def test_disconnect_and_logout_errors_are_ignored(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test that failing to disconnect or log out does not fail the update."""
    mock_client.disconnectUnit.side_effect = RuntimeError("disconnect failed")
    mock_client.logout.side_effect = RuntimeError("logout failed")
    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.LOADED


async def test_values_outside_of_a_fetch_are_ignored(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test that late websocket values and unknown devices are ignored."""

    def request(items) -> int:
        # A value for a device that is not selected
        mock_client.messagecallback(make_value("999", "MM014", "Fremd", 1, "°C"))
        for value in mock_client.values[SERIAL_1]:
            mock_client.messagecallback(value)
        return 1

    mock_client.request.side_effect = request
    await setup_integration(hass, mock_config_entry)
    coordinator = mock_config_entry.runtime_data
    assert set(coordinator.data) == {SERIAL_1}

    # A value arriving after the fetch finished
    mock_client.messagecallback(make_value(SERIAL_1, "MM014", "Spät", 99, "°C"))
    assert coordinator.data[SERIAL_1]["sensors"]["MM014"].dataValue == 45.5


async def test_missing_product_group_raises_repair_issue(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test the repair issue for a unit without productGroups.json entry."""
    mock_client.request.side_effect = KeyError("dachs08")
    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    issue_id = "missing_product_group_dachs08"
    issue = issue_registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.translation_placeholders == {
        "product_group": "dachs08",
        "model": "eLecta Ace 300 GenC",
    }

    # Logged once only, not on every update
    coordinator = mock_config_entry.runtime_data
    await coordinator.async_refresh()
    assert caplog.text.count("productGroups.json has no entry") == 1

    # The issue disappears once the group is known
    mock_client.request.side_effect = lambda items: 0
    await coordinator.async_refresh()
    assert issue_registry.async_get_issue(DOMAIN, issue_id) is None
