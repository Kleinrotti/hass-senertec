"""Support for senertec sensors."""

import logging
from typing import Any, cast

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    UnitOfEnergy,
    UnitOfLength,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo, EntityCategory
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify
from senertec.client import canipError, canipValue, energyUnit

from . import SenertecCoordinator
from .const import DOMAIN, SENERTEC_URL

_LOGGER = logging.getLogger(__name__)

# The coordinator fetches all data, entities don't update on their own
PARALLEL_UPDATES = 0

# Units reported by the Senertec portal that differ from Home Assistant's
_UNIT_ALIASES: dict[str | None, str] = {
    "Hours": UnitOfTime.HOURS,
    "Rpm": REVOLUTIONS_PER_MINUTE,
    "l": UnitOfVolume.LITERS,
}

# Device class and state class per (normalized) unit
_UNIT_CLASSES: dict[str | None, tuple[SensorDeviceClass | None, SensorStateClass | None]] = {
    UnitOfPower.WATT: (SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    UnitOfPower.KILO_WATT: (SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    UnitOfEnergy.WATT_HOUR: (SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    UnitOfEnergy.KILO_WATT_HOUR: (SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
    UnitOfTemperature.CELSIUS: (SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT),
    UnitOfTime.HOURS: (SensorDeviceClass.DURATION, SensorStateClass.TOTAL_INCREASING),
    REVOLUTIONS_PER_MINUTE: (None, SensorStateClass.MEASUREMENT),
    PERCENTAGE: (None, SensorStateClass.MEASUREMENT),
    UnitOfVolume.LITERS: (SensorDeviceClass.VOLUME_STORAGE, SensorStateClass.MEASUREMENT),
    UnitOfLength.METERS: (SensorDeviceClass.DISTANCE, SensorStateClass.MEASUREMENT),
}


async def async_setup_entry(
    hass: HomeAssistant, config_entry: ConfigEntry, async_add_entities
):
    coordinator = config_entry.runtime_data
    if coordinator.data:
        for value in coordinator.data.values():
            device = value.get("device")
            sensors = value.get("sensors", {})
            for sensor_value in sensors.values():
                async_add_entities([SenertecSensor(coordinator, sensor_value, device)])
            errors = value.get("errors", [])
            async_add_entities([SenertecErrorSensor(coordinator, errors, device)])
    else:
        _LOGGER.warning("No sensor data found")


class SenertecSensor(CoordinatorEntity, SensorEntity):
    """Representation of a senertec sensor."""

    coordinator: SenertecCoordinator

    def __init__(self, coordinator, value: canipValue, device: energyUnit):
        """Initialize the senertec sensor."""
        super().__init__(coordinator)
        self.device = device
        self._datapoint = value.sourceDatapoint
        # create a unique id from device serial + boardname which is the sensor connected to + the sensor datapoint id
        uid = "sensor." + slugify(f"{self.device.serial}_{value.sourceDatapoint}")
        self.entity_id = uid
        self._attr_unique_id = uid
        self._value: StateType = None
        self._unit = None
        self._name = None

    def _getSensor(self):
        return (
            self.coordinator.data.get(self.device.serial, {})
            .get("sensors", {})
            .get(self._datapoint)
        )

    @property
    def name(self):
        entity = self._getSensor()
        if entity is not None:
            self._name = entity.friendlyDataName
        return self._name

    @property
    def native_value(self) -> StateType:
        value = self._getSensor()
        if value is not None:
            self._value = cast(StateType, value.dataValue)
        return self._value

    @property
    def native_unit_of_measurement(self):
        value = self._getSensor()
        if value is not None and value.dataUnit != "":
            self._unit = value.dataUnit
        # Map units reported by the portal to Home Assistant's standard units
        return _UNIT_ALIASES.get(self._unit, self._unit)

    @property
    def device_class(self):
        return _UNIT_CLASSES.get(self.native_unit_of_measurement, (None, None))[0]

    @property
    def state_class(self):
        return _UNIT_CLASSES.get(self.native_unit_of_measurement, (None, None))[1]

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={
                # Serial numbers are unique identifiers within a specific domain
                (DOMAIN, self.device.serial)
            },
            name=f"{self.device.model} - {self.device.serial}",
            manufacturer="Senertec",
            model=self.device.model,
            model_id=self.device.productGroup,
            serial_number=self.device.serial,
            configuration_url=SENERTEC_URL,
        )


class SenertecErrorSensor(CoordinatorEntity, SensorEntity):
    """Representation of a senertec error sensor."""

    coordinator: SenertecCoordinator

    def __init__(self, coordinator, value: list[canipError], device: energyUnit):
        """Initialize the senertec sensor."""
        super().__init__(coordinator)
        self.device = device
        uid = "sensor." + slugify(f"{device.serial} errors")
        self.entity_id = uid
        self._attr_unique_id = uid
        self._value: StateType = None

    @property
    def name(self):
        return "Current Errors"

    @property
    def native_value(self) -> StateType:
        merged = ""
        # merge all error codes to one value/string
        for error in self.coordinator.data.get(self.device.serial, {}).get(
            "errors", {}
        ):
            merged += f"{error.code},"
        self._value = merged.removesuffix(",")
        return self._value

    @property
    def icon(self):
        return "mdi:alert"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the state attributes."""
        translation = ""
        category = ""
        timestamp = ""
        board = ""
        for error in self.coordinator.data.get(self.device.serial, {}).get(
            "errors", {}
        ):
            translation += f"{error.code}: {error.errorTranslation}\n"
            category += f"{error.code}: {error.errorCategory}\n"
            timestamp += (
                f"{error.code}: {error.timestamp.strftime('%Y-%m-%d %H:%M:%S')}\n"
            )
            board += f"{error.code}: {error.boardName}\n"
        return {
            "translation": translation,
            "category": category,
            "timestamp": timestamp,
            "board": board,
        }

    @property
    def entity_category(self):
        return EntityCategory.DIAGNOSTIC

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={
                # Serial numbers are unique identifiers within a specific domain
                (DOMAIN, self.device.serial)
            },
            name=f"{self.device.model} - {self.device.serial}",
            manufacturer="Senertec",
            model=self.device.model,
            model_id=self.device.productGroup,
            serial_number=self.device.serial,
            configuration_url=SENERTEC_URL,
        )
