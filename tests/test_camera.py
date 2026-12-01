"""Tests for thermal camera image requests."""

import asyncio
import base64
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import ClientError
from PIL import Image
import probatio
import pytest

from custom_components.thermal_vision.camera import PLATFORM_SCHEMA, ThermalVisionCamera
from custom_components.thermal_vision.client import ThermalVisionData
from homeassistant.const import STATE_UNKNOWN, UnitOfTemperature


@pytest.mark.parametrize(
    ("source", "valid"),
    [
        ({}, False),
        ({"host": "http://example.test"}, True),
        ({"pixel_sensor": "sensor.pixels"}, True),
        ({"host": "http://example.test", "pixel_sensor": "sensor.pixels"}, False),
    ],
)
def test_camera_requires_exactly_one_source(source, valid):
    """Accept exactly one camera data source."""
    config = {"platform": "thermal_vision", **source}
    if valid:
        PLATFORM_SCHEMA(config)
    else:
        with pytest.raises(probatio.Invalid):
            PLATFORM_SCHEMA(config)


@pytest.mark.parametrize("delay", [0.01, 2.0], ids=["success", "timeout"])
def test_camera_image_request(delay):
    """Return an image on a successful request or a timeout."""
    hass = Mock()
    hass.config.units.temperature_unit = UnitOfTemperature.CELSIUS
    hass.async_add_executor_job = AsyncMock(
        side_effect=lambda function, *args: function(*args)
    )
    config = PLATFORM_SCHEMA(
        {
            "platform": "thermal_vision",
            "host": "http://example.test",
            "interpolate": {"method": "disabled"},
            "session_timeout": 1,
        }
    )
    camera = ThermalVisionCamera(config, hass, session=Mock())
    camera.hass = hass

    async def get_image():
        await asyncio.sleep(delay)
        return ThermalVisionData([27.0] * 64, None, None)

    with patch(
        "custom_components.thermal_vision.camera.ThermalVisionClient.async_call",
        new_callable=AsyncMock,
        side_effect=get_image,
    ):
        image = asyncio.run(camera.async_camera_image())

    assert image.startswith(b"\xff\xd8")


@pytest.mark.parametrize(
    "error",
    [ValueError("invalid JSON"), ClientError("offline"), RuntimeError("bug")],
)
def test_camera_response_errors(error):
    """Return a fallback for invalid data but surface unexpected errors."""
    hass = Mock()
    hass.config.units.temperature_unit = UnitOfTemperature.CELSIUS
    hass.async_add_executor_job = AsyncMock(
        side_effect=lambda function, *args: function(*args)
    )
    config = PLATFORM_SCHEMA(
        {
            "platform": "thermal_vision",
            "host": "http://example.test",
            "interpolate": {"method": "disabled"},
        }
    )
    camera = ThermalVisionCamera(config, hass, session=Mock())
    camera.hass = hass

    with patch(
        "custom_components.thermal_vision.camera.ThermalVisionClient.async_call",
        new_callable=AsyncMock,
        side_effect=error,
    ):
        if isinstance(error, RuntimeError):
            with pytest.raises(RuntimeError, match="bug"):
                asyncio.run(camera.async_camera_image())
        else:
            assert asyncio.run(camera.async_camera_image()).startswith(b"\xff\xd8")


@pytest.mark.parametrize(
    ("image_format", "method", "unit"),
    [
        ("jpeg", "linear", UnitOfTemperature.CELSIUS),
        ("png", "bicubic", UnitOfTemperature.FAHRENHEIT),
    ],
)
async def test_camera_image_formats_and_overlay(image_format, method, unit):
    """Render supported formats and interpolation modes with the overlay."""
    hass = Mock()
    hass.config.units.temperature_unit = unit
    hass.async_add_executor_job = AsyncMock(
        side_effect=lambda function, *args: function(*args)
    )
    config = PLATFORM_SCHEMA(
        {
            "platform": "thermal_vision",
            "host": "http://example.test",
            "format": image_format,
            "overlay": True,
            "rotate": 180,
            "mirror": True,
            "sensor": {"rows": 4, "cols": 4},
            "interpolate": {"method": method, "rows": 4, "cols": 4},
        }
    )
    camera = ThermalVisionCamera(config, hass, session=Mock())
    camera.hass = hass
    with patch(
        "custom_components.thermal_vision.camera.ThermalVisionClient.async_call",
        new_callable=AsyncMock,
        return_value=ThermalVisionData(
            [float(value) for value in range(16)], 25.0, None
        ),
    ):
        image = await camera.async_camera_image(width=320, height=200)

    assert image is not None
    assert image.startswith(b"\xff\xd8" if image_format == "jpeg" else b"\x89PNG")
    assert camera.extra_state_attributes["min"] == pytest.approx(
        32.0 if unit == UnitOfTemperature.FAHRENHEIT else 0.0
    )
    assert camera.camera_image() == image


async def test_pixel_sensor_camera_reads_available_and_unavailable_states():
    """Update an ESPHome-backed camera image without making network requests."""
    hass = Mock()
    hass.config.units.temperature_unit = UnitOfTemperature.CELSIUS
    hass.async_add_executor_job = AsyncMock(
        side_effect=lambda function, *args: function(*args)
    )
    state = SimpleNamespace(state=STATE_UNKNOWN)
    hass.states.get.return_value = state
    config = PLATFORM_SCHEMA(
        {
            "platform": "thermal_vision",
            "pixel_sensor": "sensor.pixels",
            "preserve_aspect_ratio": False,
            "interpolate": {"method": "disabled"},
        }
    )
    camera = ThermalVisionCamera(config, hass)
    camera.hass = hass

    initial_image = await camera.async_camera_image()
    state.state = base64.b64encode(bytes(range(64))).decode()
    image = await camera.async_camera_image()

    assert image == initial_image
    assert image is not None and image.startswith(b"\xff\xd8")
    assert camera.extra_state_attributes["min"] == 0.0
    resized_image = camera.camera_image(width=320, height=200)
    assert resized_image is not None
    assert Image.open(io.BytesIO(resized_image)).size == (320, 200)


@pytest.mark.parametrize("encoded_pixels", ["!", base64.b64encode(b"short").decode()])
def test_pixel_sensor_camera_rejects_invalid_data(encoded_pixels):
    """Reject malformed or incorrectly sized pixel sensor states."""
    hass = Mock()
    hass.config.units.temperature_unit = UnitOfTemperature.CELSIUS
    hass.states.get.return_value = SimpleNamespace(state=encoded_pixels)
    config = PLATFORM_SCHEMA(
        {
            "platform": "thermal_vision",
            "pixel_sensor": "sensor.pixels",
            "interpolate": {"method": "disabled"},
        }
    )
    camera = ThermalVisionCamera(config, hass)
    camera.hass = hass

    with pytest.raises(ValueError):
        camera.camera_image()


def test_camera_requires_session_for_http_source():
    """Require the injected HTTP session when a camera uses a device URL."""
    hass = Mock()
    hass.config.units.temperature_unit = UnitOfTemperature.CELSIUS
    config = PLATFORM_SCHEMA(
        {
            "platform": "thermal_vision",
            "host": "http://example.test",
            "interpolate": {"method": "disabled"},
        }
    )

    with pytest.raises(ValueError, match="HTTP session is required"):
        ThermalVisionCamera(config, hass)


def test_pixel_camera_rejects_missing_entity_and_state():
    """Report a missing pixel source instead of silently returning a blank frame."""
    hass = Mock()
    hass.config.units.temperature_unit = UnitOfTemperature.CELSIUS
    config = PLATFORM_SCHEMA(
        {
            "platform": "thermal_vision",
            "pixel_sensor": "sensor.pixels",
            "interpolate": {"method": "disabled"},
        }
    )
    camera = ThermalVisionCamera(config, hass)
    camera.hass = hass
    hass.states.get.return_value = None

    with pytest.raises(ValueError, match="does not exist"):
        camera.camera_image()

    config.pop("pixel_sensor")
    camera_without_source = ThermalVisionCamera(config, hass)
    camera_without_source.hass = hass
    with pytest.raises(ValueError, match="pixel sensor entity is required"):
        camera_without_source.camera_image()


async def test_auto_range_tracks_sensor_span_and_minimum_difference():
    """Auto-ranging follows changing frames while honoring the minimum span."""
    hass = Mock()
    hass.config.units.temperature_unit = UnitOfTemperature.CELSIUS
    hass.async_add_executor_job = AsyncMock(
        side_effect=lambda function, *args: function(*args)
    )
    config = PLATFORM_SCHEMA(
        {
            "platform": "thermal_vision",
            "host": "http://example.test",
            "auto_range": True,
            "interpolate": {"method": "disabled"},
            "min_diff": 4,
        }
    )
    camera = ThermalVisionCamera(config, hass, session=Mock())
    camera.hass = hass
    frames = [
        ThermalVisionData([20.0] * 63 + [21.0], None, None),
        ThermalVisionData([20.0] * 63 + [24.0], None, None),
        ThermalVisionData([20.0] * 64, None, None),
    ]

    with patch(
        "custom_components.thermal_vision.camera.ThermalVisionClient.async_call",
        new_callable=AsyncMock,
        side_effect=frames,
    ):
        for _ in frames:
            await camera.async_camera_image()

    assert camera.extra_state_attributes["range_min"] == 20.0
    assert camera.extra_state_attributes["range_max"] == 24.0
