"""Publish country rules for the NGINX proxy serving Home Assistant."""

import logging
from pathlib import Path

import probatio

from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .policy import write_policy

DOMAIN = "geo_block"
_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = probatio.Schema(
    {
        DOMAIN: {
            probatio.Optional("blocked_countries", default=list): [probatio.All(str, str.upper, cv.country)],
            probatio.Optional("allowed_countries", default=list): [probatio.All(str, str.upper, cv.country)],
            probatio.Optional("log_connections", default=False): cv.boolean,
            probatio.Optional("database", default="dbip-country-lite.csv.gz"): cv.string,
        }
    },
    extra=probatio.ALLOW_EXTRA,
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Prepare both includes before the administrator reloads the proxy."""
    options = config[DOMAIN]
    database = Path(hass.config.path(options["database"]))
    try:
        await hass.async_add_executor_job(
            write_policy, database, set(options["blocked_countries"]), Path("/share/geo_block"),
            options["log_connections"], set(options["allowed_countries"]),
        )
    except (OSError, ValueError, EOFError) as err:
        _LOGGER.error("Could not generate NGINX country rules: %s", err)
        return False
    _LOGGER.info("Country rules are ready in /share/geo_block. Reload NGINX to apply changes")
    return True
