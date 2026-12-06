"""The Senertec energy systems integration integration."""

from __future__ import annotations

import json
import logging
import os

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
import voluptuous as vol

from .const import (
    DEFAULT_DUMP_WAIT_INTERVAL,
    DOMAIN,
    PLATFORMS,
    PRODUCTGROUPS_OVERRIDE_FILENAME,
    PRODUCTGROUPSPATH,
    SENERTEC_DUMP_SERVICE,
    SENERTEC_POLL_SERVICE,
    SELECTED_DEVICES,
)
from .SenertecCoordinator import SenertecCoordinator

_LOGGER = logging.getLogger(__name__)


type SenertecConfigEntry = ConfigEntry[SenertecCoordinator]


async def async_setup(hass: HomeAssistant, config: dict):
    """Set up the Senertec integration."""

    def loaded_entries() -> list[SenertecConfigEntry]:
        """Return all loaded config entries, raise if there are none."""
        entries = [
            entry
            for entry in hass.config_entries.async_entries(DOMAIN)
            if entry.state is ConfigEntryState.LOADED
        ]
        if not entries:
            raise ServiceValidationError(
                "No loaded Senertec config entry found",
                translation_domain=DOMAIN,
                translation_key="no_loaded_entry",
            )
        return entries

    async def request_update(call: ServiceCall) -> None:
        """Request an update of all loaded Senertec config entries."""
        for entry in loaded_entries():
            await entry.runtime_data.async_request_refresh()

    hass.services.async_register(DOMAIN, SENERTEC_POLL_SERVICE, request_update)

    async def dump_datapoints(call: ServiceCall) -> ServiceResponse:
        """Request all available datapoints of all selected devices and return them."""
        wait = call.data["wait"]
        devices: dict = {}
        for entry in loaded_entries():
            devices.update(await entry.runtime_data.async_dump_all_datapoints(wait))
        return {"devices": devices}

    hass.services.async_register(
        DOMAIN,
        SENERTEC_DUMP_SERVICE,
        dump_datapoints,
        schema=vol.Schema(
            {
                vol.Optional("wait", default=DEFAULT_DUMP_WAIT_INTERVAL): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=300)
                )
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )
    return True


def _loadProductGroupsOverride(path: str) -> dict | None:
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, json.JSONDecodeError) as ex:
        _LOGGER.warning("Failed to load productGroups override at %s: %s", path, ex)
        return None


async def _getProductGroups(hass: HomeAssistant):
    file = await hass.async_add_executor_job(
        open,
        PRODUCTGROUPSPATH,
    )
    supportedItems = json.load(file)
    file.close()

    override_path = hass.config.path(DOMAIN, PRODUCTGROUPS_OVERRIDE_FILENAME)
    override = await hass.async_add_executor_job(
        _loadProductGroupsOverride, override_path
    )
    if override:
        supportedItems.update(override)
        _LOGGER.info(
            "Loaded productGroups override from %s, overriding groups: %s",
            override_path,
            list(override.keys()),
        )
    return supportedItems


async def async_setup_entry(hass: HomeAssistant, entry: SenertecConfigEntry) -> bool:
    """Set up Senertec energy systems integration from a config entry."""
    _LOGGER.debug("Setting up senertec component")

    supportedItems = await _getProductGroups(hass)
    senertec_coordinator = SenertecCoordinator(
        hass,
        entry,
        supportedItems,
    )
    # Raises ConfigEntryNotReady if the first refresh fails, so Home Assistant
    # retries the setup with backoff
    await senertec_coordinator.async_config_entry_first_refresh()
    entry.runtime_data = senertec_coordinator
    _remove_unselected_devices(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


def _device_serials(device: dr.DeviceEntry) -> set[str]:
    """Return the Senertec serial numbers of a device registry entry."""
    return {ident[1] for ident in device.identifiers if ident[0] == DOMAIN}


def _remove_unselected_devices(hass: HomeAssistant, entry: SenertecConfigEntry) -> None:
    """Remove devices that are no longer selected, e.g. after a reconfigure.

    Their entities are removed together with the device.
    """
    selected = set(entry.data.get(SELECTED_DEVICES, []))
    device_registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        serials = _device_serials(device)
        if serials and not serials & selected:
            _LOGGER.debug("Removing device %s, it is no longer selected", device.name)
            device_registry.async_update_device(
                device.id, remove_config_entry_id=entry.entry_id
            )


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: SenertecConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Allow manual removal of a device that is not provided anymore."""
    data = entry.runtime_data.data or {}
    return not _device_serials(device) & set(data)


async def async_unload_entry(hass: HomeAssistant, entry: SenertecConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
