"""Thermal Vision Integration."""

import logging

from aiohttp import ClientError
import probatio

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, CONF_PLATFORM, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
import homeassistant.helpers.config_validation as cv

from .config_flow import validate_settings
from .const import DOMAIN, SERVICE_AUTO_SCALE

CONFIG_SCHEMA = cv.platform_only_config_schema(DOMAIN)

AUTO_SCALE_SERVICE_SCHEMA = probatio.Schema(
    {probatio.Required(ATTR_ENTITY_ID): cv.entity_ids}
)

_LOGGER = logging.getLogger(__name__)


async def async_setup(hass, config):
    """Set up integration services."""

    async def async_auto_scale(call):
        """Call auto scale service handler."""
        await async_handle_auto_scale_service(hass, call)

    hass.services.async_register(
        DOMAIN,
        SERVICE_AUTO_SCALE,
        async_auto_scale,
        schema=AUTO_SCALE_SERVICE_SCHEMA,
    )

    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the configured entity."""
    settings = dict(entry.options or entry.data["settings"])
    try:
        await validate_settings(hass, entry.data[CONF_PLATFORM], settings)
    except (
        ClientError,
        TimeoutError,
        ValueError,
        TypeError,
        KeyError,
        probatio.Invalid,
    ) as err:
        raise ConfigEntryNotReady(
            f"Thermal Vision source is unavailable: {err}"
        ) from err
    entry.runtime_data = settings
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(
        entry, [Platform(entry.data[CONF_PLATFORM])]
    )
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the configured entity."""
    return await hass.config_entries.async_unload_platforms(
        entry, [Platform(entry.data[CONF_PLATFORM])]
    )


async def async_handle_auto_scale_service(hass, call):
    """Handle auto scale service calls."""
    entity_id = call.data[ATTR_ENTITY_ID]
    _LOGGER.debug("Auto scale %s", entity_id)
