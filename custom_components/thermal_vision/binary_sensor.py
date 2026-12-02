"""Thermal Vision Binary Sensor."""

from datetime import datetime, timedelta
import logging
from typing import override

import aiohttp
import probatio

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_SCAN_INTERVAL,
    CONF_VERIFY_SSL,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.config_validation import (
    PLATFORM_SCHEMA as BASE_PLATFORM_SCHEMA,
)
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from .client import ThermalVisionClient
from .configuration import platform_config
from .const import DEFAULT_NAME, DEFAULT_SCAN_INTERVAL, DEFAULT_VERIFY_SSL
from .entity import ThermalVisionAvailability, ThermalVisionUpdateThrottle

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

PLATFORM_SCHEMA = BASE_PLATFORM_SCHEMA.extend(
    {
        probatio.Required(CONF_HOST): cv.url,
        probatio.Optional(CONF_NAME, default=DEFAULT_NAME): cv.string,
        probatio.Optional(CONF_VERIFY_SSL, default=DEFAULT_VERIFY_SSL): cv.boolean,
        probatio.Optional(CONF_SCAN_INTERVAL): cv.time_period,
    }
)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up the sensor platform."""
    _LOGGER.debug("async setup Thermal Vision Sensor")
    async_add_entities([ThermalVisionBinarySensor(hass, config)])


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up a binary sensor from a config entry."""
    config = PLATFORM_SCHEMA(platform_config("binary_sensor", entry.runtime_data))
    async_add_entities([ThermalVisionBinarySensor(hass, config, entry.entry_id)])


class ThermalVisionBinarySensor(ThermalVisionAvailability, BinarySensorEntity):
    """Thermal Vision Binary Sensor."""

    def __init__(
        self, hass: HomeAssistant, config: ConfigType, unique_id: str | None = None
    ) -> None:
        """Initialize Thermal Vision Binary Sensor."""
        self._hass = hass
        self._attr_unique_id = unique_id
        self._name: str | None = config.get(CONF_NAME)
        _LOGGER.debug("Initialize Thermal Vision Binary Sensor %s", self._name)

        self._verify_ssl: bool = config[CONF_VERIFY_SSL]
        self._client = ThermalVisionClient(
            config[CONF_HOST],
            async_get_clientsession(hass, verify_ssl=self._verify_ssl),
        )
        self._person_detected: bool | None = None

        self._icon = "mdi:grid"

        interval = config.get(
            CONF_SCAN_INTERVAL, timedelta(seconds=DEFAULT_SCAN_INTERVAL)
        )
        self._update_interval = interval
        self._update_throttle = ThermalVisionUpdateThrottle(interval)

    @property
    @override
    def should_poll(self) -> bool:
        """Return whether the entity should be polled."""
        return self._attr_unique_id is None

    @override
    async def async_added_to_hass(self) -> None:
        """Schedule config-entry updates at the configured interval."""
        await super().async_added_to_hass()
        if self._attr_unique_id is not None:
            self.async_on_remove(
                async_track_time_interval(
                    self.hass, self._async_scheduled_update, self._update_interval
                )
            )
            self.async_schedule_update_ha_state(force_refresh=True)

    async def _async_scheduled_update(self, _now: datetime) -> None:
        """Update at the configured interval."""
        await self.async_update(no_throttle=True)
        self.async_write_ha_state()

    @property
    @override
    def name(self) -> str | None:
        """Return the name of the sensor."""
        return self._name

    @property
    @override
    def is_on(self) -> bool | None:
        """Return the state of the sensor."""
        if self._person_detected is None:
            return None
        return bool(self._person_detected)

    @property
    @override
    def device_class(self) -> BinarySensorDeviceClass:
        """Return the device class."""
        return BinarySensorDeviceClass.OCCUPANCY

    async def async_update(self, no_throttle: bool = False) -> None:
        """Update sensor data."""
        await self._update_throttle.async_call(self._async_update, no_throttle)

    async def _async_update(self) -> None:
        try:
            data = await self._client.async_call()
            self._person_detected = data.person_detected

            if self._person_detected:
                _LOGGER.debug("%s shows a person detected", self._name)

            self._connection_restored()

        except (
            aiohttp.ClientError,
            TimeoutError,
            ValueError,
            TypeError,
            KeyError,
        ) as err:
            self._connection_failed(err)
            self._person_detected = None
