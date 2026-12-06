import asyncio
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
    CONNECT_ATTEMPTS,
    CONNECT_RETRY_DELAY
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
        # True while a full datapoint dump is running: the websocket callback
        # then collects every received value in a list instead of a dict
        self._dump_mode = False
        # Serializes regular updates and dumps, both share the client and the
        # websocket callback
        self._lock = asyncio.Lock()

    def _fetch(self, data: dict, wait: int | None = None, dump=False):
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
            data[unit.serial]["sensors"] = [] if dump else {}
            data[unit.serial]["device"] = unit
            if not self._connect_unit(unit):
                # Only a warning: if no device could be connected, UpdateFailed
                # is raised below and the coordinator logs the outage once
                _LOGGER.warning(
                    "Connection to device: %s failed after %s attempts",
                    unit.model,
                    CONNECT_ATTEMPTS,
                )
                continue
            _LOGGER.debug("Connection to device: %s successful", unit.model)
            connected += 1
            try:
                errors = self.senertec_client.getErrors()
                data[unit.serial]["errors"] = errors
                if dump:
                    self._request_all_sensors(wait)
                else:
                    self._request_sensors()
            finally:
                try:
                    self.senertec_client.disconnectUnit()
                except Exception as ex:  # noqa: BLE001 - disconnect must not mask the real error
                    _LOGGER.debug(
                        "Disconnecting from device %s failed: %s", unit.model, ex
                    )
        if connected == 0:
            raise UpdateFailed("Could not connect to any selected device")

    def _connect_unit(self, unit) -> bool:
        """Connect to a unit, retrying on transient failures.

        The Senertec portal sometimes answers with exception.notconnected
        when the unit's gateway is briefly unreachable.
        """
        for attempt in range(1, CONNECT_ATTEMPTS + 1):
            if self.senertec_client.connectUnit(unit.serial):
                return True
            if attempt < CONNECT_ATTEMPTS:
                _LOGGER.debug(
                    "Connection to device: %s failed (attempt %s/%s), retrying in %s s",
                    unit.model,
                    attempt,
                    CONNECT_ATTEMPTS,
                    CONNECT_RETRY_DELAY,
                )
                time.sleep(CONNECT_RETRY_DELAY)
        return False

    def _request_sensors(self):
        _LOGGER.debug("Requesting Senertec heating unit sensors...")
        try:
            self.senertec_client.request(self.supportedItems)
            # wait for websocket to receive data
            time.sleep(self.wait)
        except KeyError as ex:
            _LOGGER.error("Please check your productGroups.json. An entry for your heating unit model is missing. %s", ex)

    def _request_all_sensors(self, wait: int | None):
        _LOGGER.debug("Requesting all available Senertec datapoints...")
        count = self.senertec_client.request(None)
        _LOGGER.debug("Requested %s datapoints", count)
        # wait for websocket to receive data
        time.sleep(wait if wait is not None else self.wait)

    async def _run_fetch(self, dump=False, wait: int | None = None) -> dict:
        data: dict = {}
        async with self._lock:
            self._pending_data = data
            self._dump_mode = dump
            try:
                await self.hass.async_add_executor_job(
                    self._fetch, data, wait, dump
                )
            finally:
                self._pending_data = None
                self._dump_mode = False
                try:
                    await self._stop()
                except Exception as ex:  # noqa: BLE001 - logout must not mask the real error
                    _LOGGER.debug("Logout failed: %s", ex)
        return data

    async def _async_update_data(self):
        """Update senertec data."""
        _LOGGER.debug("Starting sensor data update")
        data = await self._run_fetch()
        _LOGGER.debug("Finished sensor data update")
        return data

    async def async_dump_all_datapoints(self, wait: int | None = None) -> dict:
        """Request every available datapoint of the selected devices.

        Does not touch the coordinator data, the result is only returned.
        """
        data = await self._run_fetch(dump=True, wait=wait)
        result: dict = {}
        for serial, device in data.items():
            unit = device["device"]
            result[serial] = {
                "model": unit.model,
                "product_group": getattr(unit, "productGroup", None),
                "datapoints": [
                    {
                        "datapoint": v.sourceDatapoint,
                        "name": v.friendlyDataName,
                        "board": v.boardName,
                        "value": v.dataValue,
                        "unit": v.dataUnit,
                    }
                    for v in device["sensors"]
                ],
            }
        return result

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
        if self._dump_mode:
            data[value.deviceSerial]["sensors"].append(value)
        else:
            data[value.deviceSerial]["sensors"][value.sourceDatapoint] = value
