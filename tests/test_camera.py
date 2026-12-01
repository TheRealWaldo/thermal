"""Tests for thermal camera image requests."""

import asyncio
from unittest.mock import AsyncMock, Mock, patch

import probatio
import pytest

from custom_components.thermal_vision.camera import PLATFORM_SCHEMA, ThermalVisionCamera
from homeassistant.const import UnitOfTemperature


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
    config = PLATFORM_SCHEMA(
        {
            "platform": "thermal_vision",
            "host": "http://example.test",
            "interpolate": {"method": "disabled"},
            "session_timeout": 1,
        }
    )
    camera = ThermalVisionCamera(config, hass)
    camera.hass = hass
    response = Mock()
    response.json = AsyncMock(return_value={"data": ",".join(["27"] * 64)})

    async def get_image(*args, **kwargs):
        await asyncio.sleep(delay)
        return response

    session = Mock()
    session.get = get_image
    with patch(
        "custom_components.thermal_vision.camera.async_get_clientsession",
        return_value=session,
    ):
        image = asyncio.run(camera.async_camera_image())

    assert image.startswith(b"\xff\xd8")
    assert response.json.await_count == (0 if delay > 1 else 1)


@pytest.mark.parametrize("error", [ValueError("invalid JSON"), RuntimeError("bug")])
def test_camera_response_errors(error):
    """Return a fallback for invalid data but surface unexpected errors."""
    hass = Mock()
    hass.config.units.temperature_unit = UnitOfTemperature.CELSIUS
    config = PLATFORM_SCHEMA(
        {
            "platform": "thermal_vision",
            "host": "http://example.test",
            "interpolate": {"method": "disabled"},
        }
    )
    camera = ThermalVisionCamera(config, hass)
    camera.hass = hass
    response = Mock()
    response.json = AsyncMock(side_effect=error)
    session = Mock()
    session.get = AsyncMock(return_value=response)

    with patch(
        "custom_components.thermal_vision.camera.async_get_clientsession",
        return_value=session,
    ):
        if isinstance(error, RuntimeError):
            with pytest.raises(RuntimeError, match="bug"):
                asyncio.run(camera.async_camera_image())
        else:
            assert asyncio.run(camera.async_camera_image()).startswith(b"\xff\xd8")
