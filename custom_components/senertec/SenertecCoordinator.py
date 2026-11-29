from datetime import timedelta
import logging
import time

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, CONF_SCAN_INTERVAL
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from senertec.client import canipValue, senertec
from senertec.lang import lang
from senertec.senertecerror import InvalidCredentialsError, LoginServerError

from .const import (
    CONF_LANG,
    CONF_WAIT_INTERVAL,
    DEFAULT_LANG,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_WAIT_INTERVAL,
    DOMAIN,
    SELECTED_DEVICES,
)

_LOGGER = logging.getLogger(__name__)


class SenertecCoordinator(DataUpdateCoordinator):
    """A Senertec energy systems wrapper class."""

    def __init__(self, hass, config_entry: ConfigEntry, supportedItems):
        """Initialize the Senertec energy system."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            # Name of the data. For logging purposes.
            name=DOMAIN,
            # Polling interval. Will only be polled if there are subscribers.
            update_interval=timedelta(
                minutes=config_entry.options.get(
                    CONF_SCAN_INTERVAL, DEFAULT_POLL_INTERVAL
                )
            ),
        )
        language = self.config_entry.options.get(CONF_LANG, DEFAULT_LANG)
        self.senertec_client = senertec(lang[language], _LOGGER.level)
        # wait time for websocket data
        self.wait = config_entry.options.get(CONF_WAIT_INTERVAL, DEFAULT_WAIT_INTERVAL)
        self.senertec_client.messagecallback = self._ws_callback
        self.supportedItems = supportedItems
        # Data collected during the currently running fetch. The websocket
        # callback writes into this dict; it only replaces self.data once the
        # fetch succeeded, so a failed fetch keeps the last good data.
        self._pending_data: dict | None = None

    def _fetch(self, data: dict):
        try:
            self.senertec_client.login(
                self.config_entry.data.get(CONF_EMAIL),
                self.config_entry.data.get(CONF_PASSWORD),
            )
        except InvalidCredentialsError as ex:
            raise ConfigEntryAuthFailed(
                "Credentials seem to be expired or invalid"
            ) from ex
        except LoginServerError as ex:
            raise UpdateFailed(f"Login failed: {ex}") from ex
        if not self.senertec_client.init():
            raise UpdateFailed("Init failed")
        units = self.senertec_client.getUnits()
        selected_devices = self.config_entry.data.get(SELECTED_DEVICES)
        if len(units) == 0:
            raise UpdateFailed("No devices were found")
        connected = 0
        for unit in units:
            if unit.serial not in selected_devices:
                continue
            data[unit.serial] = {}
            data[unit.serial]["sensors"] = {}
            data[unit.serial]["device"] = unit
            if not self.senertec_client.connectUnit(unit.serial):
                _LOGGER.error("Connection to device: %s failed", unit.model)
                continue
            _LOGGER.info("Connection to device: %s successful", unit.model)
            connected += 1
            errors = self.senertec_client.getErrors()
            data[unit.serial]["errors"] = errors
            self._request_sensors()
            self.senertec_client.disconnectUnit()
        if connected == 0:
            raise UpdateFailed("Could not connect to any selected device")

    def _request_sensors(self):
        _LOGGER.debug("Requesting Senertec heating unit sensors...")
        try:
            self.senertec_client.request(self.supportedItems)
            # wait for websocket to receive data
            time.sleep(self.wait)
        except KeyError as ex:
            _LOGGER.error("Please check your productGroups.json. An entry for your heating unit model is missing. %s", ex)

    async def _async_update_data(self):
        """Update senertec data."""
        _LOGGER.debug("Starting sensor data update")
        data: dict = {}
        self._pending_data = data
        try:
            await self.hass.async_add_executor_job(self._fetch, data)
        finally:
            self._pending_data = None
            try:
                await self._stop()
            except Exception as ex:  # noqa: BLE001 - logout must not mask the real error
                _LOGGER.debug("Logout failed: %s", ex)
        _LOGGER.debug("Finished sensor data update")
        return data

    async def _stop(self):
        _LOGGER.debug("Stopping Senertec energy system connection")
        await self.hass.async_add_executor_job(self.senertec_client.logout)

    def _ws_callback(self, value: canipValue):
        _LOGGER.debug("Received Sensor: %s, Value %s, Unit: %s", value.sourceDatapoint, value.dataValue, value.dataUnit)
        data = self._pending_data
        if data is None or value.deviceSerial not in data:
            _LOGGER.debug("Ignoring sensor value received outside of a running fetch")
            return
        # append the received value to the correct device
        data[value.deviceSerial]["sensors"][value.sourceDatapoint] = value
