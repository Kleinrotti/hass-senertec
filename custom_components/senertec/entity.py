"""Base entity for the Senertec energy systems integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from senertec.client import energyUnit

from .const import DOMAIN, SENERTEC_URL
from .SenertecCoordinator import SenertecCoordinator


class SenertecEntity(CoordinatorEntity[SenertecCoordinator]):
    """Base class for all entities belonging to a Senertec energy unit."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SenertecCoordinator, device: energyUnit) -> None:
        """Initialize the entity and its device."""
        super().__init__(coordinator)
        self.device = device
        self._attr_device_info = DeviceInfo(
            # Serial numbers are unique identifiers within a specific domain
            identifiers={(DOMAIN, device.serial)},
            name=f"{device.model} - {device.serial}",
            manufacturer="Senertec",
            model=device.model,
            model_id=device.productGroup,
            serial_number=device.serial,
            configuration_url=SENERTEC_URL,
        )

    @property
    def _device_data(self) -> dict:
        """Return the coordinator data of this entity's device."""
        return (self.coordinator.data or {}).get(self.device.serial, {})
