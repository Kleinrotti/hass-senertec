"""Support for senertec sensors."""

import logging
from typing import Any, cast

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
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
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.util import slugify
from senertec.client import canipValue, energyUnit

from . import SenertecConfigEntry
from .entity import SenertecEntity
from .coordinator import SenertecCoordinator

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
    hass: HomeAssistant,
    config_entry: SenertecConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Senertec sensors from the first coordinator refresh."""
    coordinator = config_entry.runtime_data
    if not coordinator.data:
        _LOGGER.warning("No sensor data found")
        return
    entities: list[SensorEntity] = []
    for value in coordinator.data.values():
        device = value["device"]
        entities.extend(
            SenertecSensor(coordinator, sensor_value, device)
            for sensor_value in value.get("sensors", {}).values()
        )
        entities.append(SenertecErrorSensor(coordinator, device))
    async_add_entities(entities)


class SenertecSensor(SenertecEntity, SensorEntity):
    """Representation of a senertec sensor."""

    def __init__(
        self, coordinator: SenertecCoordinator, value: canipValue, device: energyUnit
    ) -> None:
        """Initialize the senertec sensor."""
        super().__init__(coordinator, device)
        self._datapoint = value.sourceDatapoint
        # Unique id from device serial + datapoint id. The "sensor." prefix is
        # historical and must stay, otherwise existing entities would be lost.
        self._attr_unique_id = "sensor." + slugify(
            f"{device.serial}_{value.sourceDatapoint}"
        )
        # Fixed entity id scheme sensor.<serial>_<datapoint>: a unit model name
        # is not unique within an account, so the derived id would be ambiguous
        self.entity_id = self._attr_unique_id
        # Name and unit are kept from the last received value so they don't
        # flip while the sensor is unavailable
        self._unit: str | None = value.dataUnit or None
        self._name: str | None = value.friendlyDataName

    def _getSensor(self) -> canipValue | None:
        return self._device_data.get("sensors", {}).get(self._datapoint)

    @property
    def name(self) -> str | None:
        # Name of the datapoint only, Home Assistant prefixes the device name
        entity = self._getSensor()
        if entity is not None:
            self._name = entity.friendlyDataName
        return self._name

    @property
    def available(self) -> bool:
        # Unavailable if the datapoint was not received in the last update,
        # instead of showing an outdated value
        return super().available and self._getSensor() is not None

    @property
    def native_value(self) -> StateType:
        value = self._getSensor()
        return cast(StateType, value.dataValue) if value is not None else None

    @property
    def native_unit_of_measurement(self) -> str | None:
        value = self._getSensor()
        if value is not None and value.dataUnit != "":
            self._unit = value.dataUnit
        # Map units reported by the portal to Home Assistant's standard units
        return _UNIT_ALIASES.get(self._unit, self._unit)

    @property
    def device_class(self) -> SensorDeviceClass | None:
        return _UNIT_CLASSES.get(self.native_unit_of_measurement, (None, None))[0]

    @property
    def state_class(self) -> SensorStateClass | None:
        return _UNIT_CLASSES.get(self.native_unit_of_measurement, (None, None))[1]


class SenertecErrorSensor(SenertecEntity, SensorEntity):
    """Representation of a senertec error sensor."""

    _attr_translation_key = "current_errors"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SenertecCoordinator, device: energyUnit) -> None:
        """Initialize the senertec error sensor."""
        super().__init__(coordinator, device)
        self._attr_unique_id = "sensor." + slugify(f"{device.serial} errors")
        self.entity_id = self._attr_unique_id

    @property
    def native_value(self) -> StateType:
        # merge all error codes to one value/string
        return ",".join(error.code for error in self._device_data.get("errors", []))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the state attributes."""
        translation = ""
        category = ""
        timestamp = ""
        board = ""
        for error in self._device_data.get("errors", []):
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
