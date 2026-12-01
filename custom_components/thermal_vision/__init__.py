"""Thermal Vision Integration."""

from aiohttp import ClientError
import probatio

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, CONF_PLATFORM, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryNotReady, ServiceValidationError
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.entity_component import DATA_INSTANCES
from homeassistant.helpers.typing import ConfigType

from .camera import ThermalVisionCamera
from .config_flow import validate_settings
from .const import DOMAIN, SERVICE_AUTO_SCALE

CONFIG_SCHEMA = cv.platform_only_config_schema(DOMAIN)

AUTO_SCALE_SERVICE_SCHEMA = probatio.Schema(
    {probatio.Required(ATTR_ENTITY_ID): cv.entity_ids}
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up integration services."""

    async def async_auto_scale(call: ServiceCall) -> None:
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


async def async_handle_auto_scale_service(
    hass: HomeAssistant, call: ServiceCall
) -> None:
    """Handle auto scale service calls."""
    camera_component = hass.data.get(DATA_INSTANCES, {}).get("camera")
    cameras: list[tuple[str, ThermalVisionCamera]] = []
    for entity_id in call.data[ATTR_ENTITY_ID]:
        camera = (
            camera_component.get_entity(entity_id)
            if camera_component is not None
            else None
        )
        if not isinstance(camera, ThermalVisionCamera):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="camera_entity_not_found",
                translation_placeholders={"entity_id": entity_id},
            )
        cameras.append((entity_id, camera))

    for entity_id, camera in cameras:
        try:
            await hass.async_add_executor_job(camera.auto_scale)
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="camera_image_unavailable",
                translation_placeholders={"entity_id": entity_id},
            ) from err
        camera.async_write_ha_state()
