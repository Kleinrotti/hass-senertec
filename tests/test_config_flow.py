"""Tests for the Senertec config flow and options flow."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry
from senertec.senertecerror import InvalidCredentialsError, LoginServerError

from custom_components.senertec.const import (
    CONF_LANG,
    CONF_WAIT_INTERVAL,
    DEVICES,
    DOMAIN,
    SELECTED_DEVICES,
)

from .conftest import (
    EMAIL,
    PASSWORD,
    SERIAL_1,
    SERIAL_2,
    device_options,
    make_units,
)

USER_INPUT = {CONF_EMAIL: EMAIL, CONF_PASSWORD: PASSWORD}


def _break_client(client: MagicMock, failure: str) -> None:
    """Make the mocked client fail in the given way."""
    if failure == "cannot_connect":
        client.login.side_effect = LoginServerError("server down")
    elif failure == "invalid_auth":
        client.login.side_effect = InvalidCredentialsError("wrong password")
    elif failure == "init_failed":
        client.init.return_value = False
    elif failure == "no_units":
        client.getUnits.return_value = []
    elif failure == "unknown":
        client.login.side_effect = RuntimeError("boom")


def _fix_client(client: MagicMock) -> None:
    """Undo _break_client."""
    client.login.side_effect = None
    client.init.return_value = True
    client.getUnits.return_value = make_units()


async def test_user_flow(
    hass: HomeAssistant, mock_senertec: MagicMock, mock_setup_entry: AsyncMock
) -> None:
    """Test the full flow: credentials, device selection, entry created."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "devices"
    mock_senertec.login.assert_called_once_with(EMAIL, PASSWORD)
    mock_senertec.logout.assert_called_once()

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {SELECTED_DEVICES: [SERIAL_2]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"Senertec - {EMAIL}"
    assert result["result"].unique_id == EMAIL
    assert result["data"] == {
        CONF_EMAIL: EMAIL,
        CONF_PASSWORD: PASSWORD,
        DEVICES: device_options(SERIAL_1, SERIAL_2),
        SELECTED_DEVICES: [SERIAL_2],
    }
    assert len(mock_setup_entry.mock_calls) == 1


@pytest.mark.parametrize(
    "failure", ["cannot_connect", "invalid_auth", "init_failed", "no_units", "unknown"]
)
async def test_user_flow_errors_and_recovery(
    hass: HomeAssistant,
    mock_senertec: MagicMock,
    mock_setup_entry: AsyncMock,
    failure: str,
) -> None:
    """Test that errors are shown and the flow can recover from them."""
    _break_client(mock_senertec, failure)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": failure}

    _fix_client(mock_senertec)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["step_id"] == "devices"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {SELECTED_DEVICES: [SERIAL_1]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_requires_device_selection(
    hass: HomeAssistant, mock_senertec: MagicMock, mock_setup_entry: AsyncMock
) -> None:
    """Test that at least one device has to be selected."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {SELECTED_DEVICES: []}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "devices"
    assert result["errors"] == {"base": "no_devices_selected"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {SELECTED_DEVICES: [SERIAL_1]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_already_configured(
    hass: HomeAssistant,
    mock_senertec: MagicMock,
    mock_setup_entry: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test that the same account cannot be added twice."""
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_flow(
    hass: HomeAssistant,
    mock_senertec: MagicMock,
    mock_setup_entry: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test that new credentials can be entered."""
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: EMAIL, CONF_PASSWORD: "new-secret"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data[CONF_PASSWORD] == "new-secret"
    # The device selection must survive a reauth
    assert mock_config_entry.data[SELECTED_DEVICES] == [SERIAL_1]


async def test_reauth_flow_other_account(
    hass: HomeAssistant,
    mock_senertec: MagicMock,
    mock_setup_entry: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test that reauth with a different account is rejected."""
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: "other@example.com", CONF_PASSWORD: "x"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unique_id_mismatch"
    assert mock_config_entry.data[CONF_PASSWORD] == PASSWORD


async def test_reauth_flow_error_and_recovery(
    hass: HomeAssistant,
    mock_senertec: MagicMock,
    mock_setup_entry: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test that a wrong password during reauth shows an error."""
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})

    _break_client(mock_senertec, "invalid_auth")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: EMAIL, CONF_PASSWORD: "wrong"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}

    _fix_client(mock_senertec)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: EMAIL, CONF_PASSWORD: "new-secret"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"


async def test_reconfigure_flow(
    hass: HomeAssistant,
    mock_senertec: MagicMock,
    mock_setup_entry: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test changing the device selection."""
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    mock_senertec.login.assert_called_once_with(EMAIL, PASSWORD)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {SELECTED_DEVICES: [SERIAL_1, SERIAL_2]}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_config_entry.data[SELECTED_DEVICES] == [SERIAL_1, SERIAL_2]
    assert mock_config_entry.data[CONF_PASSWORD] == PASSWORD


async def test_reconfigure_flow_requires_device_selection(
    hass: HomeAssistant,
    mock_senertec: MagicMock,
    mock_setup_entry: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test that reconfigure needs at least one device."""
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {SELECTED_DEVICES: []}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "no_devices_selected"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {SELECTED_DEVICES: [SERIAL_2]}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_config_entry.data[SELECTED_DEVICES] == [SERIAL_2]


@pytest.mark.parametrize(
    "failure", ["cannot_connect", "invalid_auth", "init_failed", "no_units", "unknown"]
)
async def test_reconfigure_flow_errors(
    hass: HomeAssistant,
    mock_senertec: MagicMock,
    mock_setup_entry: AsyncMock,
    mock_config_entry: MockConfigEntry,
    failure: str,
) -> None:
    """Test that reconfigure aborts when the device list cannot be fetched."""
    mock_config_entry.add_to_hass(hass)
    _break_client(mock_senertec, failure)
    result = await mock_config_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == failure
    assert mock_config_entry.data[SELECTED_DEVICES] == [SERIAL_1]


async def test_options_flow(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test changing the options."""
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    options = {CONF_LANG: "German", CONF_SCAN_INTERVAL: 5, CONF_WAIT_INTERVAL: 10}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], options
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.options == options
