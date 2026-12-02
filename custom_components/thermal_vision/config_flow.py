"""Configuration flow for Thermal Vision."""

import asyncio
import base64
import binascii
import math
from typing import Any, override
from urllib.parse import urljoin

from aiohttp import ClientError
from colour import Color
import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_PLATFORM,
    CONF_SCAN_INTERVAL,
    CONF_VERIFY_SSL,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import binary_sensor, camera, sensor
from .configuration import (
    INTERPOLATE_COLS,
    INTERPOLATE_ROWS,
    ROI_BOTTOM,
    ROI_LEFT,
    ROI_RIGHT,
    ROI_TOP,
    SENSOR_COLS,
    SENSOR_ROWS,
    platform_config,
)
from .const import (
    ATTR_AVG,
    ATTR_MAX,
    ATTR_MIN,
    ATTR_PERSON_DETECTED,
    ATTR_SENSOR_TEMP,
    CONF_AUTO_RANGE,
    CONF_BOTTOM,
    CONF_COLD_COLOR,
    CONF_COLS,
    CONF_FORMAT,
    CONF_HEIGHT,
    CONF_HOT_COLOR,
    CONF_INTERPOLATE,
    CONF_LEFT,
    CONF_MAX_TEMPERATURE,
    CONF_METHOD,
    CONF_MIN_DIFFERANCE,
    CONF_MIN_TEMPERATURE,
    CONF_MIRROR,
    CONF_OVERLAY,
    CONF_PIXEL_SENSOR,
    CONF_PRESERVE_ASPECT_RATIO,
    CONF_RIGHT,
    CONF_ROI,
    CONF_ROTATE,
    CONF_ROWS,
    CONF_SENSOR,
    CONF_SESSION_TIMEOUT,
    CONF_STATE,
    CONF_TOP,
    CONF_WIDTH,
    DEFAULT_COLS,
    DEFAULT_NAME,
    DEFAULT_ROWS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

ENTITY_TYPES = ("camera", "sensor", "binary_sensor")


def _settings_schema(platform: str, values: dict[str, Any]) -> probatio.Schema:
    """Build the form for one entity type."""
    defaults: dict[str, Any] = {
        CONF_NAME: DEFAULT_NAME,
        CONF_VERIFY_SSL: False,
        CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
        SENSOR_ROWS: DEFAULT_ROWS,
        SENSOR_COLS: DEFAULT_COLS,
        CONF_STATE: ATTR_AVG,
        CONF_WIDTH: 640,
        CONF_HEIGHT: 640,
        CONF_PRESERVE_ASPECT_RATIO: True,
        CONF_ROTATE: 0,
        CONF_MIRROR: False,
        CONF_FORMAT: "jpeg",
        CONF_MIN_TEMPERATURE: 26.0,
        CONF_MAX_TEMPERATURE: 32.0,
        CONF_AUTO_RANGE: False,
        CONF_MIN_DIFFERANCE: 4,
        CONF_METHOD: "bicubic",
        INTERPOLATE_ROWS: 32,
        INTERPOLATE_COLS: 32,
        CONF_COLD_COLOR: "indigo",
        CONF_HOT_COLOR: "red",
        CONF_SESSION_TIMEOUT: 2,
        CONF_OVERLAY: False,
    }
    defaults.update(values)

    def field(key: str) -> probatio.Required:
        return probatio.Required(key, default=defaults[key])

    schema: dict[Any, Any] = {field(CONF_NAME): str}
    if platform == "camera":
        schema.update(
            {
                probatio.Optional(
                    CONF_HOST,
                    description={"suggested_value": values.get(CONF_HOST, "")},
                ): str,
                probatio.Optional(
                    CONF_PIXEL_SENSOR,
                    description={"suggested_value": values.get(CONF_PIXEL_SENSOR, "")},
                ): str,
            }
        )
    else:
        schema[probatio.Required(CONF_HOST, default=values.get(CONF_HOST, ""))] = str
    schema[field(CONF_VERIFY_SSL)] = bool
    if platform != "camera":
        schema[field(CONF_SCAN_INTERVAL)] = probatio.All(
            probatio.Coerce(int), probatio.Range(min=1)
        )
    if platform in ("camera", "sensor"):
        schema[field(SENSOR_ROWS)] = probatio.All(
            probatio.Coerce(int), probatio.Range(min=1)
        )
        schema[field(SENSOR_COLS)] = probatio.All(
            probatio.Coerce(int), probatio.Range(min=1)
        )
    if platform == "sensor":
        schema[field(CONF_STATE)] = probatio.In(
            (ATTR_AVG, ATTR_MIN, ATTR_MAX, ATTR_SENSOR_TEMP, ATTR_PERSON_DETECTED)
        )
        for key in (ROI_LEFT, ROI_TOP, ROI_RIGHT, ROI_BOTTOM):
            marker = (
                probatio.Optional(key, description={"suggested_value": values[key]})
                if key in values
                else probatio.Optional(key)
            )
            schema[marker] = cv.positive_int
    if platform == "camera":
        for key in (
            CONF_WIDTH,
            CONF_HEIGHT,
            CONF_MIN_DIFFERANCE,
            INTERPOLATE_ROWS,
            INTERPOLATE_COLS,
            CONF_SESSION_TIMEOUT,
        ):
            schema[field(key)] = probatio.All(
                probatio.Coerce(int), probatio.Range(min=1)
            )
        schema[field(CONF_ROTATE)] = probatio.All(
            probatio.Coerce(int), probatio.In((0, 180))
        )
        for key in (
            CONF_PRESERVE_ASPECT_RATIO,
            CONF_MIRROR,
            CONF_AUTO_RANGE,
            CONF_OVERLAY,
        ):
            schema[field(key)] = bool
        for key in (CONF_MIN_TEMPERATURE, CONF_MAX_TEMPERATURE):
            schema[field(key)] = probatio.Coerce(float)
        for key in (CONF_COLD_COLOR, CONF_HOT_COLOR):
            schema[field(key)] = str
        schema[field(CONF_FORMAT)] = probatio.In(("jpeg", "png"))
        schema[field(CONF_METHOD)] = probatio.In(("bicubic", "linear", "disabled"))
    return probatio.Schema(schema)


async def validate_settings(
    hass: HomeAssistant, platform: str, settings: dict[str, Any]
) -> None:
    """Validate platform options and confirm that the source is reachable."""
    config = platform_config(platform, settings)
    if platform == "camera":
        config = camera.PLATFORM_SCHEMA(config)
    elif platform == "sensor":
        config = sensor.PLATFORM_SCHEMA(config)
    else:
        config = binary_sensor.PLATFORM_SCHEMA(config)
    rows = config.get(CONF_SENSOR, {}).get(CONF_ROWS)
    cols = config.get(CONF_SENSOR, {}).get(CONF_COLS)
    if rows is not None and (rows < 1 or cols < 1):
        raise ValueError("Sensor dimensions must be positive")
    if roi := config.get(CONF_ROI):
        if not (
            roi[CONF_LEFT] <= roi[CONF_RIGHT] < cols
            and roi[CONF_TOP] <= roi[CONF_BOTTOM] < rows
        ):
            raise ValueError("Region of interest is outside the sensor")
    if platform == "camera":
        minimum = config[CONF_MIN_TEMPERATURE]
        maximum = config[CONF_MAX_TEMPERATURE]
        if (
            not math.isfinite(minimum)
            or not math.isfinite(maximum)
            or minimum >= maximum
        ):
            raise ValueError("Minimum temperature must be below maximum temperature")
        if not all(
            config[key] > 0
            for key in (
                CONF_WIDTH,
                CONF_HEIGHT,
                CONF_MIN_DIFFERANCE,
                CONF_SESSION_TIMEOUT,
            )
        ):
            raise ValueError("Camera dimensions, range and timeout must be positive")
        interpolation = config[CONF_INTERPOLATE]
        if interpolation[CONF_ROWS] < 1 or interpolation[CONF_COLS] < 1:
            raise ValueError("Interpolation dimensions must be positive")
        if interpolation[CONF_METHOD] == "bicubic" and (
            rows != cols
            or rows < 3
            or interpolation[CONF_ROWS] != interpolation[CONF_COLS]
        ):
            raise ValueError(
                "Bicubic interpolation requires square sensor and output dimensions"
            )
        Color(config[CONF_COLD_COLOR])
        Color(config[CONF_HOT_COLOR])

    if source := config.get(CONF_PIXEL_SENSOR):
        state = hass.states.get(source)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            raise ValueError("Pixel sensor is unavailable")
        try:
            decoded_pixels = base64.b64decode(state.state, validate=True)
        except binascii.Error as err:
            raise ValueError("Pixel sensor data is invalid") from err
        if len(decoded_pixels) != rows * cols:
            raise ValueError("Pixel count does not match sensor dimensions")
        return

    session = async_get_clientsession(hass, verify_ssl=config[CONF_VERIFY_SSL])
    async with (
        asyncio.timeout(5),
        session.get(urljoin(config[CONF_HOST], "raw")) as response,
    ):
        response.raise_for_status()
        payload = await response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), str):
        raise TypeError("Invalid thermal sensor response")
    pixels = [float(value) for value in payload["data"].split(",")]
    if not all(math.isfinite(value) for value in pixels):
        raise ValueError("Pixel temperatures must be finite")
    if rows is not None and len(pixels) != rows * cols:
        raise ValueError("Pixel count does not match sensor dimensions")


class ThermalVisionConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up one Thermal Vision entity."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._platform = ""

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the entity type."""
        if user_input is not None:
            self._platform = user_input[CONF_PLATFORM]
            return await self.async_step_settings()
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {probatio.Required(CONF_PLATFORM): probatio.In(ENTITY_TYPES)}
            ),
        )

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect settings and check the source."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await validate_settings(self.hass, self._platform, user_input)
            except ClientError, TimeoutError:
                errors["base"] = "cannot_connect"
            except ValueError, TypeError, KeyError, probatio.Invalid:
                errors["base"] = "invalid_data"
            else:
                return self.async_create_entry(
                    title=user_input[CONF_NAME],
                    data={CONF_PLATFORM: self._platform, "settings": user_input},
                )
        return self.async_show_form(
            step_id="settings",
            data_schema=_settings_schema(self._platform, user_input or {}),
            errors=errors,
        )

    @staticmethod
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Create an options flow."""
        return ThermalVisionOptionsFlow()


class ThermalVisionOptionsFlow(OptionsFlow):
    """Edit a Thermal Vision entity."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Update settings and reload the entity."""
        platform = self.config_entry.data[CONF_PLATFORM]
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await validate_settings(self.hass, platform, user_input)
            except ClientError, TimeoutError:
                errors["base"] = "cannot_connect"
            except ValueError, TypeError, KeyError, probatio.Invalid:
                errors["base"] = "invalid_data"
            else:
                return self.async_create_entry(title="", data=user_input)
        values = self.config_entry.options or self.config_entry.data["settings"]
        return self.async_show_form(
            step_id="init",
            data_schema=_settings_schema(platform, user_input or dict(values)),
            errors=errors,
        )
