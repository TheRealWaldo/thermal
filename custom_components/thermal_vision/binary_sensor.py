"""Thermal Vision Binary Sensor."""

from datetime import timedelta
import logging
from typing import override

import probatio
from requests.exceptions import RequestException

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_SCAN_INTERVAL,
    CONF_VERIFY_SSL,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.config_validation import (
    PLATFORM_SCHEMA as BASE_PLATFORM_SCHEMA,
)
from homeassistant.util import Throttle

from .client import ThermalVisionClient
from .configuration import platform_config
from .const import DEFAULT_NAME, DEFAULT_SCAN_INTERVAL, DEFAULT_VERIFY_SSL
from .entity import ThermalVisionAvailability

_LOGGER = logging.getLogger(__name__)

PLATFORM_SCHEMA = BASE_PLATFORM_SCHEMA.extend(
    {
        probatio.Required(CONF_HOST): cv.url,
        probatio.Optional(CONF_NAME, default=DEFAULT_NAME): cv.string,
        probatio.Optional(CONF_VERIFY_SSL, default=DEFAULT_VERIFY_SSL): cv.boolean,
        probatio.Optional(CONF_SCAN_INTERVAL): cv.time_period,
    }
)


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    """Set up the sensor platform."""
    _LOGGER.debug("async setup Thermal Vision Sensor")
    async_add_entities([ThermalVisionBinarySensor(hass, config)])


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up a binary sensor from a config entry."""
    config = PLATFORM_SCHEMA(platform_config("binary_sensor", entry.runtime_data))
    async_add_entities([ThermalVisionBinarySensor(hass, config, entry.entry_id)])


class ThermalVisionBinarySensor(ThermalVisionAvailability, BinarySensorEntity):
    """Thermal Vision Binary Sensor."""

    def __init__(self, hass, config, unique_id=None) -> None:
        """Initialize Thermal Vision Binary Sensor."""
        self._hass = hass
        self._attr_unique_id = unique_id
        self._name = config.get(CONF_NAME)
        _LOGGER.debug("Initialize Thermal Vision Binary Sensor %s", self._name)

        self._verify_ssl = config.get(CONF_VERIFY_SSL)
        self._client = ThermalVisionClient(config.get(CONF_HOST), self._verify_ssl)
        self._person_detected: object = None

        self._icon = "mdi:grid"

        interval = config.get(
            CONF_SCAN_INTERVAL, timedelta(seconds=DEFAULT_SCAN_INTERVAL)
        )
        self.update = Throttle(interval)(self._update)

    @property
    @override
    def should_poll(self):
        """Return whether the entity should be polled."""
        return True

    @property
    @override
    def name(self):
        """Return the name of the sensor."""
        return self._name

    @property
    @override
    def is_on(self):
        """Return the state of the sensor."""
        if self._person_detected is None:
            return None
        return bool(self._person_detected)

    @property
    @override
    def device_class(self):
        """Return the device class."""
        return BinarySensorDeviceClass.OCCUPANCY

    def _update(self) -> None:
        try:
            self._client.call()
            self._person_detected = self._client.get_person_detected()

            if self._person_detected:
                _LOGGER.debug("%s shows a person detected", self._name)

            self._connection_restored()

        except (RequestException, ValueError, TypeError, KeyError) as err:
            self._connection_failed(err)
            self._person_detected = None
