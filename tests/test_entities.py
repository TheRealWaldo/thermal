"""Tests for thermal sensor availability and state."""

from datetime import datetime, timedelta
import logging
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import ClientConnectionError, ClientError
import probatio
import pytest

from custom_components.thermal_vision.binary_sensor import (
    PLATFORM_SCHEMA as BINARY_SENSOR_PLATFORM_SCHEMA,
    ThermalVisionBinarySensor,
)
from custom_components.thermal_vision.client import ThermalVisionData
from custom_components.thermal_vision.const import (
    ATTR_AVG,
    ATTR_SENSOR_TEMP,
    CONF_STATE,
)
from custom_components.thermal_vision.sensor import (
    PLATFORM_SCHEMA as SENSOR_PLATFORM_SCHEMA,
    ThermalVisionSensor,
)
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_SCAN_INTERVAL,
    CONF_VERIFY_SSL,
)


@pytest.fixture
def config():
    """Provide a sensor configuration."""
    return {
        CONF_HOST: "http://example.test",
        CONF_NAME: "Thermal",
        CONF_VERIFY_SSL: False,
        CONF_STATE: ATTR_AVG,
    }


@pytest.mark.parametrize(
    "schema", [SENSOR_PLATFORM_SCHEMA, BINARY_SENSOR_PLATFORM_SCHEMA]
)
def test_sensor_schema_requires_host(schema):
    """Validate sensor platforms using current Home Assistant schemas."""
    assert schema({"platform": "thermal_vision", "host": "http://example.test"})
    with pytest.raises(probatio.Invalid):
        schema({"platform": "thermal_vision"})


async def test_sensor_connection_failure_and_recovery(config, caplog):
    """Log connection transitions and recover the temperature."""
    client = Mock()
    client.async_call = AsyncMock(
        side_effect=[
            ClientConnectionError("offline"),
            ClientConnectionError("offline"),
            ThermalVisionData([20.0] * 64, None, None),
        ]
    )
    with (
        patch(
            "custom_components.thermal_vision.sensor.ThermalVisionClient",
            return_value=client,
        ),
        patch("custom_components.thermal_vision.sensor.async_get_clientsession"),
    ):
        sensor = ThermalVisionSensor(None, config)

    with caplog.at_level(
        logging.INFO, logger="custom_components.thermal_vision.entity"
    ):
        await sensor.async_update(no_throttle=True)
        assert not sensor.available
        await sensor.async_update(no_throttle=True)
        await sensor.async_update(no_throttle=True)

    assert sensor.available
    assert sensor.native_value == 20.0
    assert (
        len([record for record in caplog.records if record.name.endswith(".entity")])
        == 2
    )


async def test_missing_occupancy_is_unknown_not_unavailable(config):
    """Keep the entity available when occupancy is missing."""
    client = Mock()
    client.async_call = AsyncMock(
        side_effect=[
            ThermalVisionData([20.0] * 64, None, True),
            ThermalVisionData([20.0] * 64, None, None),
            ThermalVisionData([20.0] * 64, None, False),
        ]
    )
    with (
        patch(
            "custom_components.thermal_vision.binary_sensor.ThermalVisionClient",
            return_value=client,
        ),
        patch("custom_components.thermal_vision.binary_sensor.async_get_clientsession"),
    ):
        sensor = ThermalVisionBinarySensor(None, config)

    for expected in (True, None, False):
        await sensor.async_update(no_throttle=True)
        assert sensor.available
        assert sensor.is_on is expected


async def test_binary_sensor_connection_failure_and_recovery(config, caplog):
    """Mark the occupancy sensor unavailable until it recovers."""
    client = Mock()
    client.async_call = AsyncMock(
        side_effect=[
            ClientConnectionError("offline"),
            ThermalVisionData([20.0] * 64, None, False),
        ]
    )
    with (
        patch(
            "custom_components.thermal_vision.binary_sensor.ThermalVisionClient",
            return_value=client,
        ),
        patch("custom_components.thermal_vision.binary_sensor.async_get_clientsession"),
    ):
        sensor = ThermalVisionBinarySensor(None, config)

    with caplog.at_level(
        logging.INFO, logger="custom_components.thermal_vision.entity"
    ):
        await sensor.async_update(no_throttle=True)
        assert not sensor.available
        await sensor.async_update(no_throttle=True)

    assert sensor.available
    assert sensor.is_on is False
    assert (
        len([record for record in caplog.records if record.name.endswith(".entity")])
        == 2
    )


async def test_missing_temperature_is_unknown_not_unavailable(config):
    """Keep the entity available when the sensor temperature is missing."""
    config[CONF_STATE] = ATTR_SENSOR_TEMP
    client = Mock()
    client.async_call = AsyncMock(
        return_value=ThermalVisionData([20.0] * 64, None, None)
    )
    with (
        patch(
            "custom_components.thermal_vision.sensor.ThermalVisionClient",
            return_value=client,
        ),
        patch("custom_components.thermal_vision.sensor.async_get_clientsession"),
    ):
        sensor = ThermalVisionSensor(None, config)

    await sensor.async_update(no_throttle=True)

    assert sensor.available
    assert sensor.native_value is None


async def test_invalid_pixel_data_makes_sensor_unavailable(config):
    """Mark the sensor unavailable when the pixel count is invalid."""
    client = Mock()
    client.async_call = AsyncMock(return_value=ThermalVisionData([20.0], None, None))
    with (
        patch(
            "custom_components.thermal_vision.sensor.ThermalVisionClient",
            return_value=client,
        ),
        patch("custom_components.thermal_vision.sensor.async_get_clientsession"),
    ):
        sensor = ThermalVisionSensor(None, config)

    await sensor.async_update(no_throttle=True)

    assert not sensor.available


@pytest.mark.parametrize(
    "entity_type", [ThermalVisionSensor, ThermalVisionBinarySensor]
)
@pytest.mark.parametrize(
    "error", [ClientError("offline"), TimeoutError(), ValueError("invalid payload")]
)
async def test_request_errors_mark_entities_unavailable(config, entity_type, error):
    """Mark both entity types unavailable for malformed responses."""
    client = Mock()
    client.async_call = AsyncMock(side_effect=error)
    module = (
        "custom_components.thermal_vision.sensor"
        if entity_type is ThermalVisionSensor
        else "custom_components.thermal_vision.binary_sensor"
    )
    with (
        patch(f"{module}.ThermalVisionClient", return_value=client),
        patch(f"{module}.async_get_clientsession"),
    ):
        sensor = entity_type(None, config)
        await sensor.async_update(no_throttle=True)

    assert not sensor.available


async def test_sensor_updates_are_throttled(config):
    """Avoid repeated requests within the configured update interval."""
    config[CONF_SCAN_INTERVAL] = timedelta(hours=1)
    client = Mock()
    client.async_call = AsyncMock(
        return_value=ThermalVisionData([20.0] * 64, None, None)
    )
    with (
        patch(
            "custom_components.thermal_vision.sensor.ThermalVisionClient",
            return_value=client,
        ),
        patch("custom_components.thermal_vision.sensor.async_get_clientsession"),
    ):
        sensor = ThermalVisionSensor(None, config)

    await sensor.async_update()
    await sensor.async_update()

    client.async_call.assert_awaited_once()


@pytest.mark.parametrize(
    ("entity_type", "module"),
    [
        (ThermalVisionSensor, "custom_components.thermal_vision.sensor"),
        (
            ThermalVisionBinarySensor,
            "custom_components.thermal_vision.binary_sensor",
        ),
    ],
)
async def test_config_entry_entities_schedule_updates_at_configured_interval(
    hass, config, entity_type, module
):
    """Use each UI-created entity's configured interval instead of platform polling."""
    interval = timedelta(seconds=5)
    config[CONF_SCAN_INTERVAL] = interval
    client = Mock()
    client.async_call = AsyncMock(
        return_value=ThermalVisionData([20.0] * 64, None, False)
    )
    with (
        patch(f"{module}.ThermalVisionClient", return_value=client),
        patch(f"{module}.async_get_clientsession"),
        patch(f"{module}.async_track_time_interval") as track_interval,
    ):
        entity = entity_type(hass, config, "entry")
        entity.hass = hass
        entity.async_schedule_update_ha_state = Mock()
        entity.async_write_ha_state = Mock()

        await entity.async_added_to_hass()
        callback = track_interval.call_args.args[1]
        await callback(datetime.now())

    assert not entity.should_poll
    track_interval.assert_called_once_with(hass, callback, interval)
    entity.async_schedule_update_ha_state.assert_called_once_with(force_refresh=True)
    client.async_call.assert_awaited_once()
    entity.async_write_ha_state.assert_called_once()


@pytest.mark.parametrize(
    ("state_type", "expected_value"),
    [
        ("average", 13.5),
        ("min", 9.0),
        ("max", 18.0),
        ("sensor_temp", 20.5),
        ("person_detected", True),
    ],
)
async def test_sensor_state_modes_and_region_of_interest(
    config, state_type, expected_value
):
    """Expose selected values and apply ROI consistently to the temperature grid."""
    config[CONF_STATE] = state_type
    config["sensor"] = {"rows": 8, "cols": 8}
    config["roi"] = {"left": 1, "top": 1, "right": 2, "bottom": 2}
    client = Mock()
    client.async_call = AsyncMock(
        return_value=ThermalVisionData(
            [float(value) for value in range(64)], 20.5, True
        )
    )
    with (
        patch(
            "custom_components.thermal_vision.sensor.ThermalVisionClient",
            return_value=client,
        ),
        patch("custom_components.thermal_vision.sensor.async_get_clientsession"),
    ):
        sensor = ThermalVisionSensor(None, config)

    await sensor.async_update(no_throttle=True)

    assert sensor.native_value == expected_value
    assert sensor.extra_state_attributes["min"] == 9.0
    assert sensor.extra_state_attributes["max"] == 18.0
    assert sensor.extra_state_attributes["min_index"] == 0
    assert sensor.extra_state_attributes["max_index"] == 3
    if state_type == "person_detected":
        assert sensor.state_class is None
        assert sensor.native_unit_of_measurement is None
        assert sensor.device_class is None
    else:
        assert sensor.state_class is not None
        assert sensor.native_unit_of_measurement is not None
        assert sensor.device_class is not None
