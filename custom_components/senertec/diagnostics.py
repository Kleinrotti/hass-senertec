"""Diagnostics support for the Senertec energy systems integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from . import SenertecConfigEntry
from .const import DEVICES, SELECTED_DEVICES

# DEVICES and SELECTED_DEVICES contain the serial numbers of the units
TO_REDACT = {CONF_EMAIL, CONF_PASSWORD, DEVICES, SELECTED_DEVICES}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SenertecConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    devices = []
    # Serial numbers are replaced by an index. The unit object also holds the
    # address and contact person, so only harmless fields are exported.
    for index, device in enumerate((coordinator.data or {}).values(), start=1):
        unit = device.get("device")
        sensors = device.get("sensors", {})
        devices.append(
            {
                "device": f"device_{index}",
                "model": getattr(unit, "model", None),
                "product_group": getattr(unit, "productGroup", None),
                "item_number": getattr(unit, "itemNumber", None),
                "online": getattr(unit, "online", None),
                "connected": getattr(unit, "connected", None),
                "sensors": [
                    {
                        "datapoint": value.sourceDatapoint,
                        "name": value.friendlyDataName,
                        "board": value.boardName,
                        "value": value.dataValue,
                        "unit": value.dataUnit,
                    }
                    for value in sensors.values()
                ],
                "errors": [
                    {
                        "code": error.code,
                        "translation": error.errorTranslation,
                        "category": error.errorCategory,
                        "board": error.boardName,
                        "counter": error.counter,
                        "current": error.currentError,
                        "timestamp": error.timestamp.isoformat(),
                    }
                    for error in device.get("errors", [])
                ],
            }
        )

    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
            "selected_device_count": len(entry.data.get(SELECTED_DEVICES, [])),
        },
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "last_exception": repr(coordinator.last_exception)
            if coordinator.last_exception
            else None,
            "update_interval": str(coordinator.update_interval),
        },
        "devices": devices,
    }
