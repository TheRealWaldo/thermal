"""Thermal Vision Sensor."""

from datetime import datetime, timedelta
import logging
from typing import Any, override

import aiohttp
import numpy as np
import probatio

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_SCAN_INTERVAL,
    CONF_VERIFY_SSL,
    UnitOfTemperature,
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
from .const import (
    ATTR_AVG,
    ATTR_MAX,
    ATTR_MAX_INDEX,
    ATTR_MIN,
    ATTR_MIN_INDEX,
    ATTR_PERSON_DETECTED,
    ATTR_SENSOR_TEMP,
    CONF_BOTTOM,
    CONF_COLS,
    CONF_LEFT,
    CONF_RIGHT,
    CONF_ROI,
    CONF_ROWS,
    CONF_SENSOR,
    CONF_STATE,
    CONF_TOP,
    DEFAULT_COLS,
    DEFAULT_NAME,
    DEFAULT_ROWS,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_STATE,
    DEFAULT_VERIFY_SSL,
)
from .entity import ThermalVisionAvailability, ThermalVisionUpdateThrottle

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

PLATFORM_SCHEMA = BASE_PLATFORM_SCHEMA.extend(
    {
        probatio.Required(CONF_HOST): cv.url,
        probatio.Optional(CONF_NAME, default=DEFAULT_NAME): cv.string,
        probatio.Optional(CONF_VERIFY_SSL, default=DEFAULT_VERIFY_SSL): cv.boolean,
        probatio.Optional(CONF_SCAN_INTERVAL): cv.time_period,
        probatio.Optional(CONF_STATE, default=DEFAULT_STATE): probatio.All(
            cv.string,
            probatio.In(
                (
                    ATTR_MIN,
                    ATTR_MAX,
                    ATTR_AVG,
                    ATTR_SENSOR_TEMP,
                    ATTR_PERSON_DETECTED,
                )
            ),
        ),
        probatio.Optional(CONF_ROI): probatio.Schema(
            {
                probatio.Required(CONF_LEFT): cv.positive_int,
                probatio.Required(CONF_TOP): cv.positive_int,
                probatio.Required(CONF_RIGHT): cv.positive_int,
                probatio.Required(CONF_BOTTOM): cv.positive_int,
            }
        ),
        probatio.Optional(CONF_SENSOR): probatio.Schema(
            {
                probatio.Required(CONF_ROWS, default=DEFAULT_ROWS): cv.positive_int,
                probatio.Required(CONF_COLS, default=DEFAULT_COLS): cv.positive_int,
            }
        ),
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
    async_add_entities([ThermalVisionSensor(hass, config)])


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up a sensor from a config entry."""
    config = PLATFORM_SCHEMA(platform_config("sensor", entry.runtime_data))
    async_add_entities([ThermalVisionSensor(hass, config, entry.entry_id)])


class ThermalVisionSensor(ThermalVisionAvailability, SensorEntity):
    """Thermal Vision Sensor."""

    def __init__(
        self, hass: HomeAssistant, config: ConfigType, unique_id: str | None = None
    ) -> None:
        """Initialize Thermal Vision Sensor."""
        self._hass = hass
        self._attr_unique_id = unique_id
        self._name: str | None = config.get(CONF_NAME)
        _LOGGER.debug("Initialize Thermal Vision Sensor %s", self._name)

        self._verify_ssl: bool = config[CONF_VERIFY_SSL]
        self._client = ThermalVisionClient(
            config[CONF_HOST],
            async_get_clientsession(hass, verify_ssl=self._verify_ssl),
        )
        self._person_detected: bool | None = None

        self._state: float | bool | None = None
        self._icon = "mdi:grid"

        self._average_temp: float | None = None
        self._min_temp: float | None = None
        self._max_temp: float | None = None
        self._min_index: int | None = None
        self._max_index: int | None = None
        self._sensor_temp: float | None = None

        self._state_type: str = config[CONF_STATE]
        if self._state_type == ATTR_PERSON_DETECTED:
            _LOGGER.warning(
                "Thermal Vision Sensor (%s) using the state of %s is deprecated.  Use new binary_sensor.",
                self._name,
                ATTR_PERSON_DETECTED,
            )

        sensor = config.get(CONF_SENSOR)
        self._rows: int
        self._cols: int
        if sensor:
            self._rows = sensor.get(CONF_ROWS, DEFAULT_ROWS)
            self._cols = sensor.get(CONF_COLS, DEFAULT_COLS)
        else:
            self._rows = DEFAULT_ROWS
            self._cols = DEFAULT_COLS

        roi = config.get(CONF_ROI)
        if roi:
            self._roi: dict[str, int] = {
                "left": roi[CONF_LEFT],
                "top": roi[CONF_TOP],
                "right": roi[CONF_RIGHT],
                "bottom": roi[CONF_BOTTOM],
            }
        else:
            self._roi = {
                "left": 0,
                "top": 0,
                "right": self._cols - 1,
                "bottom": self._rows - 1,
            }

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
    def native_value(self) -> float | bool | None:
        """Return the state of the sensor."""
        return self._state

    @property
    @override
    def state_class(self) -> SensorStateClass | None:
        """Return the state class of the sensor."""
        if self._state_type == ATTR_PERSON_DETECTED:
            return None
        return SensorStateClass.MEASUREMENT

    @property
    @override
    def native_unit_of_measurement(self) -> UnitOfTemperature | None:
        """Return the unit of measurement."""
        if self._state_type == ATTR_PERSON_DETECTED:
            return None
        return UnitOfTemperature.CELSIUS

    @property
    @override
    def device_class(self) -> SensorDeviceClass | None:
        """Return the device class."""
        if self._state_type == ATTR_PERSON_DETECTED:
            return None
        return SensorDeviceClass.TEMPERATURE

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the attributes of the sensor."""
        return {
            ATTR_AVG: self._average_temp,
            ATTR_MIN: self._min_temp,
            ATTR_MAX: self._max_temp,
            ATTR_MIN_INDEX: self._min_index,
            ATTR_MAX_INDEX: self._max_index,
            ATTR_SENSOR_TEMP: self._sensor_temp,
            ATTR_PERSON_DETECTED: self._person_detected,
        }

    @property
    @override
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return self._icon

    def _set_state(self) -> None:
        """Set state based on sensor type."""
        if self._state_type == ATTR_MAX:
            self._state = self._max_temp
        elif self._state_type == ATTR_MIN:
            self._state = self._min_temp
        elif self._state_type == ATTR_AVG:
            self._state = self._average_temp
        elif self._state_type == ATTR_SENSOR_TEMP:
            self._state = self._sensor_temp
        elif self._state_type == ATTR_PERSON_DETECTED:
            self._state = self._person_detected

    async def async_update(self, no_throttle: bool = False) -> None:
        """Update sensor data."""
        await self._update_throttle.async_call(self._async_update, no_throttle)

    async def _async_update(self) -> None:
        try:
            data = await self._client.async_call()
            self._sensor_temp = data.temperature
            self._person_detected = data.person_detected
            pixels = np.reshape(data.pixels, (self._rows, self._cols))

            pixels = pixels[
                self._roi[CONF_TOP] : self._roi[CONF_BOTTOM] + 1,
                self._roi[CONF_LEFT] : self._roi[CONF_RIGHT] + 1,
            ]

            self._average_temp = np.average(pixels)
            self._min_temp = np.amin(pixels)
            self._max_temp = np.amax(pixels)

            self._min_index = np.argmin(pixels).item()
            self._max_index = np.argmax(pixels).item()

            self._set_state()
            self._connection_restored()

        except (
            aiohttp.ClientError,
            TimeoutError,
            ValueError,
            TypeError,
            KeyError,
        ) as err:
            self._connection_failed(err)
            self._state = None
