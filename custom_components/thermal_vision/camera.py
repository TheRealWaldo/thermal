"""Thermal Vision Camera."""

import asyncio
import base64
from collections.abc import Sequence
import io
import logging
import threading
import time
from typing import Any, override

import aiohttp
from aiohttp import ClientSession
from colour import Color
import numpy as np
from PIL import Image, ImageDraw
import probatio

from homeassistant.components.camera import (
    PLATFORM_SCHEMA as CAMERA_PLATFORM_SCHEMA,
    Camera,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_VERIFY_SSL,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.util.unit_conversion import TemperatureConverter

from .client import ThermalVisionClient
from .configuration import platform_config
from .const import (
    CONF_AUTO_RANGE,
    CONF_COLD_COLOR,
    CONF_COLS,
    CONF_FORMAT,
    CONF_HEIGHT,
    CONF_HOT_COLOR,
    CONF_INTERPOLATE,
    CONF_MAX_TEMPERATURE,
    CONF_METHOD,
    CONF_MIN_DIFFERANCE,
    CONF_MIN_TEMPERATURE,
    CONF_MIRROR,
    CONF_OVERLAY,
    CONF_PIXEL_SENSOR,
    CONF_PRESERVE_ASPECT_RATIO,
    CONF_ROTATE,
    CONF_ROWS,
    CONF_SENSOR,
    CONF_SESSION_TIMEOUT,
    CONF_WIDTH,
    DEFAULT_COLD_COLOR,
    DEFAULT_COLS,
    DEFAULT_FORMAT,
    DEFAULT_HOT_COLOR,
    DEFAULT_IMAGE_HEIGHT,
    DEFAULT_IMAGE_WIDTH,
    DEFAULT_MAX_TEMPERATURE,
    DEFAULT_METHOD,
    DEFAULT_MIN_TEMPERATURE,
    DEFAULT_MIRROR,
    DEFAULT_NAME,
    DEFAULT_OVERLAY,
    DEFAULT_PRESERVE_ASPECT_RATIO,
    DEFAULT_ROTATE,
    DEFAULT_ROWS,
    DEFAULT_SESSION_TIMEOUT,
    DEFAULT_VERIFY_SSL,
)
from .interpolate import interpolate
from .utils import constrain, map_value

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

PLATFORM_SCHEMA = probatio.All(
    CAMERA_PLATFORM_SCHEMA.extend(
        {
            probatio.Exclusive(CONF_HOST, "source"): cv.url,
            probatio.Exclusive(CONF_PIXEL_SENSOR, "source"): cv.entity_id,
            probatio.Optional(CONF_NAME, default=DEFAULT_NAME): cv.string,
            probatio.Optional(CONF_VERIFY_SSL, default=DEFAULT_VERIFY_SSL): cv.boolean,
            probatio.Optional(CONF_WIDTH, default=DEFAULT_IMAGE_WIDTH): cv.positive_int,
            probatio.Optional(
                CONF_HEIGHT, default=DEFAULT_IMAGE_HEIGHT
            ): cv.positive_int,
            probatio.Optional(
                CONF_PRESERVE_ASPECT_RATIO, default=DEFAULT_PRESERVE_ASPECT_RATIO
            ): cv.boolean,
            probatio.Optional(CONF_AUTO_RANGE, default=False): cv.boolean,
            probatio.Optional(CONF_MIN_DIFFERANCE, default=4): cv.positive_int,
            probatio.Optional(
                CONF_MIN_TEMPERATURE, default=DEFAULT_MIN_TEMPERATURE
            ): probatio.All(
                probatio.Coerce(float),
                probatio.Range(min=0, max=100),
                msg="invalid min temperature",
            ),
            probatio.Optional(
                CONF_MAX_TEMPERATURE, default=DEFAULT_MAX_TEMPERATURE
            ): probatio.All(
                probatio.Coerce(float),
                probatio.Range(min=0, max=100),
                msg="invalid max temperature",
            ),
            probatio.Optional(CONF_SENSOR): probatio.Schema(
                {
                    probatio.Required(CONF_ROWS): cv.positive_int,
                    probatio.Required(CONF_COLS): cv.positive_int,
                }
            ),
            probatio.Optional(CONF_INTERPOLATE): probatio.Schema(
                {
                    probatio.Optional(CONF_ROWS): cv.positive_int,
                    probatio.Optional(CONF_COLS): cv.positive_int,
                    probatio.Optional(CONF_METHOD, default=DEFAULT_METHOD): cv.string,
                }
            ),
            probatio.Optional(CONF_FORMAT, default=DEFAULT_FORMAT): cv.string,
            probatio.Optional(CONF_MIRROR, default=DEFAULT_MIRROR): cv.boolean,
            probatio.Optional(CONF_ROTATE, default=DEFAULT_ROTATE): cv.positive_int,
            probatio.Optional(CONF_COLD_COLOR, default=DEFAULT_COLD_COLOR): cv.string,
            probatio.Optional(CONF_HOT_COLOR, default=DEFAULT_HOT_COLOR): cv.string,
            probatio.Optional(
                CONF_SESSION_TIMEOUT, default=DEFAULT_SESSION_TIMEOUT
            ): cv.positive_int,
            probatio.Optional(CONF_OVERLAY, default=DEFAULT_OVERLAY): cv.boolean,
        }
    ),
    probatio.AtLeastOne(CONF_HOST, CONF_PIXEL_SENSOR),
)


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up camera component."""
    _LOGGER.debug("async setup Thermal camera")
    session = (
        async_get_clientsession(
            hass, verify_ssl=config.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)
        )
        if config.get(CONF_HOST)
        else None
    )
    entity = await hass.async_add_executor_job(
        ThermalVisionCamera, config, hass, None, session
    )
    async_add_entities([entity])


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up a camera from a config entry."""
    config = PLATFORM_SCHEMA(platform_config("camera", entry.runtime_data))
    session = (
        async_get_clientsession(
            hass, verify_ssl=config.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)
        )
        if config.get(CONF_HOST)
        else None
    )
    entity = await hass.async_add_executor_job(
        ThermalVisionCamera, config, hass, entry.entry_id, session
    )
    async_add_entities([entity])


class ThermalVisionCamera(Camera):
    """A camera component producing thermal image from grid sensor data."""

    def __init__(
        self,
        config: ConfigType,
        hass: HomeAssistant,
        unique_id: str | None = None,
        session: ClientSession | None = None,
    ) -> None:
        """Initialize the component."""
        super().__init__()
        self._attr_unique_id = unique_id
        self._name = config.get(CONF_NAME)
        _LOGGER.debug("Initialize Thermal camera %s", self._name)

        self._host: str | None = config.get(CONF_HOST)
        self._pixel_sensor: str | None = config.get(CONF_PIXEL_SENSOR)

        self._image_width: int = config[CONF_WIDTH]
        self._image_height: int = config[CONF_HEIGHT]
        self._preserve_aspect_ratio: bool = config[CONF_PRESERVE_ASPECT_RATIO]
        self._min_temperature: float = config[CONF_MIN_TEMPERATURE]
        self._max_temperature: float = config[CONF_MAX_TEMPERATURE]
        self._pixel_min_temp: float = self._min_temperature
        self._pixel_max_temp: float = self._min_temperature
        self._color_depth = 1024
        self._rotate: int = config[CONF_ROTATE]
        self._mirror: bool = config[CONF_MIRROR]
        self._format: str = config[CONF_FORMAT]
        self._session_timeout: int = config[CONF_SESSION_TIMEOUT]
        self._overlay: bool = config[CONF_OVERLAY]
        self._min_diff: int = config[CONF_MIN_DIFFERANCE]
        self._fps: int | None = None
        self._temperature_unit = hass.config.units.temperature_unit
        _LOGGER.debug("Temperature unit %s", self._temperature_unit)

        sensor = config.get(
            CONF_SENSOR, {CONF_ROWS: DEFAULT_ROWS, CONF_COLS: DEFAULT_COLS}
        )
        self._rows = sensor.get(CONF_ROWS, DEFAULT_ROWS)
        self._cols = sensor.get(CONF_COLS, DEFAULT_COLS)

        interpolate = config.get(
            CONF_INTERPOLATE,
            {CONF_ROWS: 32, CONF_COLS: 32, CONF_METHOD: DEFAULT_METHOD},
        )
        self._interpolate_rows: int = interpolate.get(CONF_ROWS, 32)
        self._interpolate_cols: int = interpolate.get(CONF_COLS, 32)
        self._method: str = interpolate.get(CONF_METHOD, DEFAULT_METHOD)

        self._auto_range: bool = config[CONF_AUTO_RANGE]
        self._verify_ssl: bool = config[CONF_VERIFY_SSL]

        color_cold = config[CONF_COLD_COLOR]
        color_hot = config[CONF_HOT_COLOR]
        colors = list(Color(color_cold).range_to(Color(color_hot), self._color_depth))
        self._colors: list[tuple[int, int, int]]
        self._colors = [
            (int(c.red * 255), int(c.green * 255), int(c.blue * 255)) for c in colors
        ]
        self._client: ThermalVisionClient | None = None
        self._last_pixels: list[float] | None = None
        self._frame_lock = threading.RLock()
        self._async_image_lock = asyncio.Lock()
        if self._host:
            if session is None:
                raise ValueError("An HTTP session is required for a device URL")
            self._client = ThermalVisionClient(
                self._host,
                session,
                timeout=self._session_timeout,
            )

        self._setup_default_image()

    @property
    @override
    def name(self) -> str | None:
        """Return the component name."""
        return self._name

    @property
    @override
    def should_poll(self) -> bool:
        """Need to poll for attributes."""
        return True

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the camera state attributes."""
        with self._frame_lock:
            return {
                "fps": self._fps,
                "min": self._pixel_min_temp
                if self._temperature_unit == UnitOfTemperature.CELSIUS
                else TemperatureConverter.convert(
                    self._pixel_min_temp,
                    UnitOfTemperature.CELSIUS,
                    UnitOfTemperature.FAHRENHEIT,
                ),
                "max": self._pixel_max_temp
                if self._temperature_unit == UnitOfTemperature.CELSIUS
                else TemperatureConverter.convert(
                    self._pixel_max_temp,
                    UnitOfTemperature.CELSIUS,
                    UnitOfTemperature.FAHRENHEIT,
                ),
                "range_min": self._min_temperature
                if self._temperature_unit == UnitOfTemperature.CELSIUS
                else TemperatureConverter.convert(
                    self._min_temperature,
                    UnitOfTemperature.CELSIUS,
                    UnitOfTemperature.FAHRENHEIT,
                ),
                "range_max": self._max_temperature
                if self._temperature_unit == UnitOfTemperature.CELSIUS
                else TemperatureConverter.convert(
                    self._max_temperature,
                    UnitOfTemperature.CELSIUS,
                    UnitOfTemperature.FAHRENHEIT,
                ),
            }

    @override
    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Pull image from camera."""
        async with self._async_image_lock:
            if self._host:
                start = time.perf_counter()
                try:
                    async with asyncio.timeout(self._session_timeout):
                        assert self._client is not None
                        data = await self._client.async_call()
                        image = await self.hass.async_add_executor_job(
                            self._render_frame, data.pixels, width, height
                        )

                except TimeoutError:
                    _LOGGER.warning("Timeout getting camera image from %s", self._name)
                    with self._frame_lock:
                        return self._default_image

                except aiohttp.ClientError as err:
                    _LOGGER.error(
                        "Error getting new camera image from %s: %s", self._name, err
                    )
                    with self._frame_lock:
                        return self._default_image

                except (ValueError, TypeError, KeyError, IndexError, OSError) as err:
                    _LOGGER.error("Failed to generate camera (%s)", err)
                    with self._frame_lock:
                        return self._default_image

                with self._frame_lock:
                    self._fps = int(1 / (time.perf_counter() - start))
                return image

            pixels = self._read_pixel_sensor()
            if pixels is not None:
                return await self.hass.async_add_executor_job(
                    self._render_frame, pixels, width, height
                )
            with self._frame_lock:
                return self._default_image

    @override
    def camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Get image for camera."""
        with self._frame_lock:
            self._set_size(width, height)
            if self._host:
                return self._default_image
            pixels = self._read_pixel_sensor()
            if pixels is not None:
                return self._render_frame(pixels, width, height)
            return self._default_image

    def auto_scale(self) -> None:
        """Set the color range to the latest pixel temperatures."""
        with self._frame_lock:
            if self._last_pixels is None:
                raise ValueError("No camera image is available to scale")

            previous_range = (
                self._pixel_min_temp,
                self._pixel_max_temp,
                self._min_temperature,
                self._max_temperature,
            )
            self._pixel_min_temp = min(self._last_pixels)
            self._pixel_max_temp = max(self._last_pixels)
            self._min_temperature = self._pixel_min_temp
            self._max_temperature = max(
                self._pixel_max_temp, self._min_temperature + self._min_diff
            )
            try:
                image = self._camera_image(self._last_pixels)
            except Exception:
                (
                    self._pixel_min_temp,
                    self._pixel_max_temp,
                    self._min_temperature,
                    self._max_temperature,
                ) = previous_range
                raise
            self._default_image = image

    def _render_frame(
        self, pixels: Sequence[float], width: int | None, height: int | None
    ) -> bytes:
        """Render and commit a frame with its matching metadata."""
        frame_pixels = list(pixels)
        with self._frame_lock:
            previous_state = (
                self._pixel_min_temp,
                self._pixel_max_temp,
                self._min_temperature,
                self._max_temperature,
                self._image_width,
                self._image_height,
            )
            self._set_size(width, height)
            try:
                self._setup_range(frame_pixels)
                image = self._camera_image(frame_pixels)
            except Exception:
                (
                    self._pixel_min_temp,
                    self._pixel_max_temp,
                    self._min_temperature,
                    self._max_temperature,
                    self._image_width,
                    self._image_height,
                ) = previous_state
                raise
            self._last_pixels = frame_pixels
            self._default_image = image
            return image

    def _set_size(self, width: int | None = None, height: int | None = None) -> None:
        """Set output image size."""
        with self._frame_lock:
            if width:
                self._image_width = width

            if self._preserve_aspect_ratio and width:
                self._image_height = int(width * (self._rows / self._cols))
            elif height:
                self._image_height = height

    def _read_pixel_sensor(self) -> list[float] | None:
        """Decode pixels from the configured Home Assistant sensor."""
        if self._pixel_sensor is None:
            raise ValueError("A pixel sensor entity is required")
        pixel_state = self.hass.states.get(self._pixel_sensor)
        if pixel_state is None:
            raise ValueError(f"Pixel sensor {self._pixel_sensor} does not exist")
        encoded_pixels = pixel_state.state
        if encoded_pixels in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None

        data = [char * 0.25 for char in base64.b64decode(encoded_pixels, validate=True)]
        if len(data) != self._rows * self._cols:
            raise ValueError("Pixel count does not match sensor dimensions")
        return data

    def _setup_range(self, pixels: Sequence[float]) -> None:
        """Perform auto-ranging."""
        self._pixel_min_temp = float(min(pixels))
        self._pixel_max_temp = float(max(pixels))
        if self._auto_range:
            _LOGGER.debug("Minimum temperature %s", self._pixel_min_temp)
            _LOGGER.debug("Maximum temperature %s", self._pixel_max_temp)
            if (
                self._pixel_min_temp != self._pixel_max_temp
                and self._pixel_max_temp > self._pixel_min_temp
                and not (
                    self._pixel_min_temp == self._min_temperature
                    and self._pixel_max_temp == self._max_temperature
                )
            ):
                self._min_temperature = self._pixel_min_temp
                self._max_temperature = self._pixel_max_temp
                diff = self._max_temperature - self._min_temperature

                if diff < self._min_diff:
                    self._max_temperature = self._min_temperature + self._min_diff

    def _setup_default_image(self) -> None:
        """Set up a default image."""
        self._default_image = self._camera_image(
            [self._min_temperature] * (self._rows * self._cols)
        )

    def _camera_image(self, pixels: Sequence[float]) -> bytes:
        """Create image from thermal camera pixels (temperatures)."""
        # Map to colors depth range
        mapped_pixels = [
            map_value(
                p,
                self._min_temperature,
                self._max_temperature,
                0,
                self._color_depth - 1,
            )
            for p in pixels
        ]
        grid = np.asarray(mapped_pixels, dtype=np.float64).reshape(
            (self._rows, self._cols)
        )
        # Rotate (flip)
        if self._rotate == 180:
            grid = np.flip(grid, 0)
        # Mirror
        if self._mirror:
            grid = np.flip(grid, 1)

        if self._method != "disabled":
            # Input / output grid
            xi = np.linspace(0, self._cols - 1, self._cols)
            yi = np.linspace(0, self._rows - 1, self._rows)
            xo = np.linspace(0, self._cols - 1, self._interpolate_cols)
            yo = np.linspace(0, self._rows - 1, self._interpolate_rows)
            # Interpolate
            interpolation = interpolate(xi, yi, grid, xo, yo, self._method)
            # Draw surface
            image = Image.new("RGB", (self._image_width, self._image_height))
            draw = ImageDraw.Draw(image)
            # Pixel size
            pixel_width = self._image_width / self._interpolate_cols
            pixel_height = self._image_height / self._interpolate_rows
            # Draw intepolated image
            for y, row in enumerate(interpolation):
                for x, pixel in enumerate(row):
                    color_index = constrain(int(pixel), 0, self._color_depth - 1)
                    x0 = pixel_width * x
                    y0 = pixel_height * y
                    x1 = x0 + pixel_width
                    y1 = y0 + pixel_height
                    draw.rectangle(((x0, y0), (x1, y1)), fill=self._colors[color_index])
        else:
            image = Image.new("RGB", (self._image_width, self._image_height))
            draw = ImageDraw.Draw(image)
            pixel_width = self._image_width / self._cols
            pixel_height = self._image_height / self._rows
            for y, row in enumerate(grid):
                for x, pixel in enumerate(row):
                    color_index = constrain(int(pixel), 0, self._color_depth - 1)
                    x0 = pixel_width * x
                    y0 = pixel_height * y
                    x1 = x0 + pixel_width
                    y1 = y0 + pixel_height
                    draw.rectangle(((x0, y0), (x1, y1)), fill=self._colors[color_index])

        # Add overlay
        if self._overlay:
            min_temp = (
                self._pixel_min_temp
                if self._temperature_unit == UnitOfTemperature.CELSIUS
                else TemperatureConverter.convert(
                    self._pixel_min_temp,
                    UnitOfTemperature.CELSIUS,
                    UnitOfTemperature.FAHRENHEIT,
                )
            )
            max_temp = (
                self._pixel_max_temp
                if self._temperature_unit == UnitOfTemperature.CELSIUS
                else TemperatureConverter.convert(
                    self._pixel_max_temp,
                    UnitOfTemperature.CELSIUS,
                    UnitOfTemperature.FAHRENHEIT,
                )
            )
            min_temperature = (
                self._min_temperature
                if self._temperature_unit == UnitOfTemperature.CELSIUS
                else TemperatureConverter.convert(
                    self._min_temperature,
                    UnitOfTemperature.CELSIUS,
                    UnitOfTemperature.FAHRENHEIT,
                )
            )
            max_temperature = (
                self._max_temperature
                if self._temperature_unit == UnitOfTemperature.CELSIUS
                else TemperatureConverter.convert(
                    self._max_temperature,
                    UnitOfTemperature.CELSIUS,
                    UnitOfTemperature.FAHRENHEIT,
                )
            )

            draw.multiline_text(
                (10, 10),
                f"Min: {min_temp}{self._temperature_unit}\nMax: {max_temp}{self._temperature_unit}\nRange: {min_temperature}{self._temperature_unit} - {max_temperature}{self._temperature_unit}",
                fill=(255, 255, 0),
            )

        # Return image
        with io.BytesIO() as output:
            if self._format == "jpeg":
                image.save(
                    output,
                    format=self._format,
                    quality=80,
                    optimize=True,
                    progressive=True,
                )
            else:
                image.save(output, format=self._format)
            return output.getvalue()
