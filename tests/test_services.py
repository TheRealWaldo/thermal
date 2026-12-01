"""Tests for Thermal Vision actions."""

from unittest.mock import AsyncMock, Mock, patch

import pytest

from custom_components.thermal_vision import async_setup
from custom_components.thermal_vision.camera import PLATFORM_SCHEMA, ThermalVisionCamera
from custom_components.thermal_vision.client import ThermalVisionData
from custom_components.thermal_vision.const import DOMAIN, SERVICE_AUTO_SCALE
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_component import DATA_INSTANCES

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


def _camera(hass):
    config = PLATFORM_SCHEMA(
        {
            "platform": DOMAIN,
            "host": "http://thermal.local",
            "interpolate": {"method": "disabled"},
        }
    )
    camera = ThermalVisionCamera(config, hass, session=Mock())
    camera.hass = hass
    return camera


async def test_auto_scale_uses_latest_camera_image(hass):
    """Scale a loaded camera to its latest pixel range."""
    camera = _camera(hass)
    camera.async_write_ha_state = Mock()
    camera_component = Mock()
    camera_component.get_entity.return_value = camera
    hass.data.setdefault(DATA_INSTANCES, {})["camera"] = camera_component

    with patch(
        "custom_components.thermal_vision.camera.ThermalVisionClient.async_call",
        new_callable=AsyncMock,
        return_value=ThermalVisionData([20.0] * 63 + [21.0], None, None),
    ):
        await camera.async_camera_image()

    assert await async_setup(hass, {})
    await hass.services.async_call(
        DOMAIN,
        SERVICE_AUTO_SCALE,
        {ATTR_ENTITY_ID: ["camera.thermal"]},
        blocking=True,
    )

    assert camera.extra_state_attributes["range_min"] == 20.0
    assert camera.extra_state_attributes["range_max"] == 24.0
    camera.async_write_ha_state.assert_called_once()


async def test_auto_scale_rejects_unloaded_camera(hass):
    """Report a service error when the requested camera is not loaded."""
    camera_component = Mock()
    camera_component.get_entity.return_value = None
    hass.data.setdefault(DATA_INSTANCES, {})["camera"] = camera_component
    await async_setup(hass, {})

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_AUTO_SCALE,
            {ATTR_ENTITY_ID: ["camera.missing"]},
            blocking=True,
        )


async def test_auto_scale_requires_a_previous_image(hass):
    """Report a useful service error before the camera has produced an image."""
    camera = _camera(hass)
    camera_component = Mock()
    camera_component.get_entity.return_value = camera
    hass.data.setdefault(DATA_INSTANCES, {})["camera"] = camera_component
    await async_setup(hass, {})

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_AUTO_SCALE,
            {ATTR_ENTITY_ID: ["camera.thermal"]},
            blocking=True,
        )
