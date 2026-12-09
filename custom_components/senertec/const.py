"""Constants for the Senertec energy systems integration integration."""

from pathlib import Path
from typing import Final

import voluptuous as vol
from voluptuous import All, Range

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, CONF_SCAN_INTERVAL, Platform

DOMAIN = "senertec"
DEFAULT_POLL_INTERVAL: Final = 10
DEFAULT_WAIT_INTERVAL: Final = 5
DEFAULT_LANG = "English"
SELECTED_DEVICES = "selected_devices"
DEVICES = "devices"
LANGUAGES = ["German", "English"]
CONF_LANG: Final = "sensor_lang"
CONF_WAIT_INTERVAL: Final = "wait_interval"
PLATFORMS: Final = [Platform.SENSOR]
SENERTEC_POLL_SERVICE: Final = "senertec"
SENERTEC_DUMP_SERVICE: Final = "dump_datapoints"
DEFAULT_DUMP_WAIT_INTERVAL: Final = 60
SENERTEC_URL = "https://dachsconnect.senertec.com"
PRODUCTGROUPSPATH = Path(Path(__file__).parent.resolve(), "productGroups.json")
PRODUCTGROUPS_OVERRIDE_FILENAME = "productGroups.override.json"
PRODUCTGROUPS_DOCS_URL = (
    "https://github.com/Kleinrotti/hass-senertec#overriding-productgroupsjson"
)
# Number of attempts to connect to a unit before giving up
CONNECT_ATTEMPTS = 3
# Seconds to wait between connection attempts
CONNECT_RETRY_DELAY = 5

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): str,
        vol.Required(CONF_PASSWORD): str,
    }
)

OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(
            CONF_LANG,
            default=DEFAULT_LANG,
        ): vol.In(LANGUAGES),
        vol.Required(
            CONF_SCAN_INTERVAL,
            default=DEFAULT_POLL_INTERVAL,
        ): All(int, Range(min=1, max=60)),
        vol.Required(
            CONF_WAIT_INTERVAL,
            default=DEFAULT_WAIT_INTERVAL,
        ): All(int, Range(min=2, max=60)),
    }
)
