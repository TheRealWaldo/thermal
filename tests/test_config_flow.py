"""Tests for configuring Thermal Vision entities."""

import base64
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import ClientConnectionError
import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.thermal_vision.client import ThermalVisionData
from custom_components.thermal_vision.config_flow import (
    _settings_schema,
    validate_settings,
)
from custom_components.thermal_vision.configuration import platform_config
from custom_components.thermal_vision.const import DOMAIN
from homeassistant import config_entries
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_PLATFORM,
    CONF_VERIFY_SSL,
    STATE_UNAVAILABLE,
)
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.setup import async_setup_component

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def test_flow_creates_sensor_entry(hass):
    """Create one sensor through the Home Assistant config flow."""
    with (
        patch(
            "custom_components.thermal_vision.config_flow.validate_settings",
            new_callable=AsyncMock,
        ),
        patch(
            "custom_components.thermal_vision.async_setup_entry",
            new_callable=AsyncMock,
            return_value=True,
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert result["type"] is FlowResultType.FORM
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PLATFORM: "sensor"}
        )
        assert result["step_id"] == "settings"
        settings = result["data_schema"](
            {CONF_HOST: "http://example.test", CONF_NAME: "Kitchen"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], settings
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Kitchen"
    assert result["data"][CONF_PLATFORM] == "sensor"
    assert result["data"]["settings"]["sensor_rows"] == 8


async def test_flow_reports_connection_failure(hass):
    """Show a retryable error when the source cannot be reached."""
    with patch(
        "custom_components.thermal_vision.config_flow.validate_settings",
        new_callable=AsyncMock,
        side_effect=ClientConnectionError("offline"),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PLATFORM: "binary_sensor"}
        )
        settings = result["data_schema"](
            {CONF_HOST: "http://example.test", CONF_NAME: "Kitchen"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], settings
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "cannot_connect"


async def test_flow_reports_invalid_settings(hass):
    """Keep the form open with a translated validation error."""
    with patch(
        "custom_components.thermal_vision.config_flow.validate_settings",
        new_callable=AsyncMock,
        side_effect=ValueError("invalid settings"),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PLATFORM: "sensor"}
        )
        settings = result["data_schema"](
            {CONF_HOST: "http://example.test", CONF_NAME: "Kitchen"}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], settings
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "invalid_data"


async def test_options_flow_reports_connection_and_settings_errors(hass):
    """Show connection and data errors while reconfiguring an existing entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_PLATFORM: "sensor",
            "settings": {
                CONF_NAME: "Kitchen",
                CONF_HOST: "http://example.test",
            },
        },
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.thermal_vision.config_flow.validate_settings",
        new_callable=AsyncMock,
        side_effect=[ClientConnectionError("offline"), ValueError("invalid settings")],
    ):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        settings = result["data_schema"](
            {CONF_HOST: "http://example.test", CONF_NAME: "Kitchen"}
        )
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], settings
        )
        assert result["errors"]["base"] == "cannot_connect"
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], settings
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "invalid_data"


async def test_validate_pixel_sensor(hass):
    """Validate an ESPHome pixel sensor without making a network request."""
    hass.states.async_set("sensor.pixels", base64.b64encode(bytes(range(64))).decode())
    settings = {
        CONF_NAME: "Camera",
        CONF_VERIFY_SSL: False,
        "pixel_sensor": "sensor.pixels",
        "sensor_rows": 8,
        "sensor_cols": 8,
        "interpolate_rows": 32,
        "interpolate_cols": 32,
        "method": "disabled",
    }

    await validate_settings(hass, "camera", settings)
    hass.states.async_set("sensor.pixels", base64.b64encode(b"short").decode())
    with pytest.raises(ValueError, match="Pixel count"):
        await validate_settings(hass, "camera", settings)
    hass.states.async_set("sensor.pixels", "unavailable")
    with pytest.raises(ValueError, match="unavailable"):
        await validate_settings(hass, "camera", settings)
    hass.states.async_set("sensor.pixels", "not-base64")
    with pytest.raises(ValueError, match="invalid"):
        await validate_settings(hass, "camera", settings)


async def test_validate_http_sensor(hass):
    """Validate HTTP response data and pixel dimensions."""
    response = MagicMock()
    response.json = AsyncMock(return_value={"data": ",".join(["20"] * 64)})
    response.__aenter__ = AsyncMock(return_value=response)
    response.__aexit__ = AsyncMock(return_value=None)
    session = MagicMock()
    session.get.return_value = response
    settings = {
        CONF_NAME: "Sensor",
        CONF_HOST: "http://example.test",
        CONF_VERIFY_SSL: False,
        "sensor_rows": 8,
        "sensor_cols": 8,
    }

    with patch(
        "custom_components.thermal_vision.config_flow.async_get_clientsession",
        return_value=session,
    ):
        await validate_settings(hass, "sensor", settings)
        response.json.return_value = {"data": "20"}
        with pytest.raises(ValueError, match="Pixel count"):
            await validate_settings(hass, "sensor", settings)
        response.json.return_value = {"data": ",".join(["nan"] * 64)}
        with pytest.raises(ValueError, match="finite"):
            await validate_settings(hass, "sensor", settings)
        response.json.return_value = []
        with pytest.raises(TypeError, match="Invalid thermal sensor response"):
            await validate_settings(hass, "sensor", settings)


async def test_validate_settings_rejects_nonpositive_sensor_dimensions(hass):
    """Keep the defensive dimension check even if a platform schema regresses."""
    with (
        patch(
            "custom_components.thermal_vision.config_flow.sensor.PLATFORM_SCHEMA",
            return_value={"sensor": {"rows": 0, "cols": 0}},
        ),
        pytest.raises(ValueError, match="Sensor dimensions"),
    ):
        await validate_settings(
            hass,
            "sensor",
            {"sensor_rows": 1, "sensor_cols": 1},
        )


def test_advanced_settings_are_mapped():
    """Preserve advanced UI options in the platform configuration."""
    config = platform_config(
        "sensor",
        {
            "sensor_rows": 6,
            "sensor_cols": 7,
            "roi_left": 1,
            "roi_top": 2,
            "roi_right": 5,
            "roi_bottom": 4,
            "state": "max",
            "scan_interval": 30,
        },
    )
    assert config["sensor"] == {"rows": 6, "cols": 7}
    assert config["roi"] == {"left": 1, "top": 2, "right": 5, "bottom": 4}
    assert config["state"] == "max"
    assert config["scan_interval"] == 30


@pytest.mark.parametrize(
    ("saved_source", "submitted_source", "expected_key", "expected_value"),
    [
        (
            {CONF_HOST: "http://example.test"},
            {"pixel_sensor": "sensor.pixels"},
            "pixel_sensor",
            "sensor.pixels",
        ),
        (
            {"pixel_sensor": "sensor.pixels"},
            {CONF_HOST: "http://example.test"},
            CONF_HOST,
            "http://example.test",
        ),
    ],
)
def test_camera_source_options_can_be_switched(
    saved_source, submitted_source, expected_key, expected_value
):
    """Do not restore an old source when the user switches camera inputs."""
    schema = _settings_schema("camera", {CONF_NAME: "Camera", **saved_source})
    settings = schema(submitted_source)

    config = platform_config("camera", settings)

    assert config[expected_key] == expected_value
    other_key = "pixel_sensor" if expected_key == CONF_HOST else CONF_HOST
    assert other_key not in config


def test_cleared_roi_is_not_restored_from_saved_values():
    """Allow all ROI fields to be cleared to disable the crop."""
    schema = _settings_schema(
        "sensor",
        {
            CONF_NAME: "Sensor",
            CONF_HOST: "http://example.test",
            "sensor_rows": 8,
            "sensor_cols": 8,
            "roi_left": 1,
            "roi_top": 2,
            "roi_right": 5,
            "roi_bottom": 4,
        },
    )
    settings = schema({})

    config = platform_config("sensor", settings)

    assert "roi" not in config


@pytest.mark.parametrize("platform", ["camera", "sensor", "binary_sensor"])
async def test_forms_serialize(hass, platform):
    """All entity forms can be serialized for the Home Assistant frontend."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    probatio.to_field_list(
        result["data_schema"], custom_serializer=cv.custom_serializer
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PLATFORM: platform}
    )
    fields = probatio.to_field_list(
        result["data_schema"], custom_serializer=cv.custom_serializer
    )
    assert {field["name"] for field in fields} >= {CONF_HOST, CONF_NAME}


@pytest.mark.parametrize(
    ("platform", "source"),
    [
        ("camera", {CONF_HOST: "http://example.test", "method": "disabled"}),
        ("camera", {"pixel_sensor": "sensor.pixels", "method": "disabled"}),
        ("sensor", {CONF_HOST: "http://example.test"}),
        ("binary_sensor", {CONF_HOST: "http://example.test"}),
    ],
)
async def test_entry_lifecycle(hass, platform, source):
    """Create, reload and unload real platforms without changing entity identity."""
    hass.states.async_set("sensor.pixels", base64.b64encode(bytes(range(64))).decode())
    response = MagicMock()
    response.json = AsyncMock(return_value={"data": ",".join(["20"] * 64)})
    response.__aenter__ = AsyncMock(return_value=response)
    response.__aexit__ = AsyncMock(return_value=None)
    session = MagicMock()
    session.get.return_value = response
    with (
        patch(
            "custom_components.thermal_vision.config_flow.async_get_clientsession",
            return_value=session,
        ),
        patch(
            "custom_components.thermal_vision.client.ThermalVisionClient.async_call",
            new_callable=AsyncMock,
            return_value=ThermalVisionData([20.0] * 64, 20.0, False),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PLATFORM: platform}
        )
        settings = result["data_schema"]({CONF_NAME: "Kitchen", **source})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], settings
        )
        await hass.async_block_till_done()
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        assert entry.state is config_entries.ConfigEntryState.LOADED
        registry = er.async_get(hass)
        entity_id = registry.async_get_entity_id(platform, DOMAIN, entry.entry_id)
        assert entity_id is not None
        assert hass.states.get(entity_id) is not None

        result = await hass.config_entries.options.async_init(entry.entry_id)
        probatio.to_field_list(
            result["data_schema"], custom_serializer=cv.custom_serializer
        )
        settings[CONF_NAME] = "Updated Kitchen"
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], settings
        )
        await hass.async_block_till_done()
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert entry.options[CONF_NAME] == "Updated Kitchen"
        assert entry.state is config_entries.ConfigEntryState.LOADED
        assert (
            registry.async_get_entity_id(platform, DOMAIN, entry.entry_id) == entity_id
        )
        assert hass.states.get(entity_id) is not None

        assert await hass.config_entries.async_unload(entry.entry_id)
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE


@pytest.mark.parametrize(
    "updates",
    [
        {"cold_color": "not-a-color"},
        {"min_temp": 40, "max_temp": 30},
        {"width": 0},
        {"interpolate_rows": 0},
        {"sensor_rows": 4, "sensor_cols": 8, "method": "bicubic"},
        {"interpolate_rows": 16, "interpolate_cols": 32, "method": "bicubic"},
    ],
)
async def test_invalid_camera_settings(hass, updates):
    """Reject configurations that would fail while constructing an entity."""
    settings = {
        CONF_NAME: "Camera",
        "pixel_sensor": "sensor.pixels",
        "sensor_rows": 8,
        "sensor_cols": 8,
        "interpolate_rows": 32,
        "interpolate_cols": 32,
        "method": "disabled",
        **updates,
    }
    with pytest.raises((ValueError, probatio.Invalid)):
        await validate_settings(hass, "camera", settings)


@pytest.mark.parametrize(
    "roi",
    [
        {"roi_left": 0},
        {"roi_left": 2, "roi_top": 0, "roi_right": 1, "roi_bottom": 7},
        {"roi_left": 0, "roi_top": 0, "roi_right": 8, "roi_bottom": 7},
    ],
)
async def test_invalid_roi(hass, roi):
    """Reject incomplete, reversed and out-of-bounds regions."""
    with pytest.raises(ValueError):
        await validate_settings(
            hass,
            "sensor",
            {
                CONF_NAME: "Sensor",
                CONF_HOST: "http://example.test",
                "sensor_rows": 8,
                "sensor_cols": 8,
                **roi,
            },
        )


async def test_entry_retries_when_source_is_offline(hass):
    """Retry setup rather than loading an unavailable source."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_PLATFORM: "binary_sensor",
            "settings": {CONF_NAME: "Kitchen", CONF_HOST: "http://example.test"},
        },
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.thermal_vision.validate_settings",
        new_callable=AsyncMock,
        side_effect=ClientConnectionError("offline"),
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        assert entry.state is config_entries.ConfigEntryState.SETUP_RETRY


async def test_yaml_platforms_still_load(hass):
    """Existing YAML configurations continue to load each platform."""
    config = {
        "camera": [
            {
                CONF_PLATFORM: DOMAIN,
                CONF_NAME: "Thermal Camera",
                CONF_HOST: "http://example.test",
                "interpolate": {"method": "disabled"},
            }
        ],
        "sensor": [
            {
                CONF_PLATFORM: DOMAIN,
                CONF_NAME: "Thermal Sensor",
                CONF_HOST: "http://example.test",
            }
        ],
        "binary_sensor": [
            {
                CONF_PLATFORM: DOMAIN,
                CONF_NAME: "Thermal Occupancy",
                CONF_HOST: "http://example.test",
            }
        ],
    }
    with (
        patch(
            "custom_components.thermal_vision.client.ThermalVisionClient.async_call",
            new_callable=AsyncMock,
            return_value=ThermalVisionData([20.0] * 64, 20.0, False),
        ),
    ):
        for platform in config:
            assert await async_setup_component(hass, platform, config)
        await hass.async_block_till_done()

    assert hass.states.get("camera.thermal_camera") is not None
    assert hass.states.get("sensor.thermal_sensor") is not None
    assert hass.states.get("binary_sensor.thermal_occupancy") is not None
