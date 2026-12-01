"""Thermal Vision Binary Sensor"""

import logging

from datetime import timedelta

import voluptuous as vol
from requests.exceptions import RequestException

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.config_validation import PLATFORM_SCHEMA

from homeassistant.util import Throttle

from homeassistant.const import (
    CONF_NAME,
    CONF_HOST,
    CONF_SCAN_INTERVAL,
    CONF_VERIFY_SSL,
)

from .const import (
    DEFAULT_NAME,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_VERIFY_SSL,
)

from .client import ThermalVisionClient
from .entity import ThermalVisionAvailability

_LOGGER = logging.getLogger(__name__)

PLATFORM_SCHEMA = vol.All(
    PLATFORM_SCHEMA.extend(
        {
            vol.Required(CONF_HOST): cv.url,
            vol.Optional(CONF_NAME, default=DEFAULT_NAME): cv.string,
            vol.Optional(CONF_VERIFY_SSL, default=DEFAULT_VERIFY_SSL): cv.boolean,
            vol.Optional(CONF_SCAN_INTERVAL): cv.time_period,
        }
    )
)


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    """Set up the sensor platform."""
    _LOGGER.debug("async setup Thermal Vision Sensor")
    async_add_entities([ThermalVisionBinarySensor(hass, config)])


class ThermalVisionBinarySensor(ThermalVisionAvailability, BinarySensorEntity):
    """Thermal Vision Binary Sensor"""

    def __init__(self, hass, config) -> None:
        """Initialize Thermal Vision Binary Sensor"""
        self._hass = hass
        self._name = config.get(CONF_NAME)
        _LOGGER.debug(f"Initialize Thermal Vision Binary Sensor {self._name}")

        self._verify_ssl = config.get(CONF_VERIFY_SSL)
        self._client = ThermalVisionClient(config.get(CONF_HOST), self._verify_ssl)
        self._person_detected = None

        self._icon = "mdi:grid"

        interval = config.get(
            CONF_SCAN_INTERVAL, timedelta(seconds=DEFAULT_SCAN_INTERVAL)
        )
        self.update = Throttle(interval)(self._update)

    @property
    def should_poll(self):
        return True

    @property
    def name(self):
        """Return the name of the sensor."""
        return self._name

    @property
    def is_on(self):
        """Return the state of the sensor."""
        if self._person_detected is None:
            return None
        return bool(self._person_detected)

    @property
    def device_class(self):
        """Return the device class."""
        return BinarySensorDeviceClass.OCCUPANCY

    def _update(self) -> None:
        try:
            self._client.call()
            self._person_detected = self._client.get_person_detected()

            if self._person_detected:
                _LOGGER.debug(f"{self._name} shows a person detected")

            self._connection_restored()

        except (RequestException, ValueError, TypeError, KeyError) as err:
            self._connection_failed(err)
            self._person_detected = None
