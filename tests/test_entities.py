"""Tests for thermal sensor availability and state."""

import logging
from unittest.mock import Mock, patch

import probatio
import pytest
from requests.exceptions import ConnectionError

from custom_components.thermal_vision.binary_sensor import (
    PLATFORM_SCHEMA as BINARY_SENSOR_PLATFORM_SCHEMA,
    ThermalVisionBinarySensor,
)
from custom_components.thermal_vision.const import (
    ATTR_AVG,
    ATTR_SENSOR_TEMP,
    CONF_STATE,
)
from custom_components.thermal_vision.sensor import (
    PLATFORM_SCHEMA as SENSOR_PLATFORM_SCHEMA,
    ThermalVisionSensor,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_VERIFY_SSL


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


def test_sensor_connection_failure_and_recovery(config, caplog):
    """Log connection transitions and recover the temperature."""
    client = Mock()
    client.call.side_effect = [
        ConnectionError("offline"),
        ConnectionError("offline"),
        None,
    ]
    client.get_raw.return_value = [20.0] * 64
    client.get_temp.return_value = None
    client.get_person_detected.return_value = None
    with patch(
        "custom_components.thermal_vision.sensor.ThermalVisionClient",
        return_value=client,
    ):
        sensor = ThermalVisionSensor(None, config)

    with caplog.at_level(
        logging.INFO, logger="custom_components.thermal_vision.entity"
    ):
        sensor.update(no_throttle=True)
        assert not sensor.available
        sensor.update(no_throttle=True)
        sensor.update(no_throttle=True)

    assert sensor.available
    assert sensor.native_value == 20.0
    assert (
        len([record for record in caplog.records if record.name.endswith(".entity")])
        == 2
    )


def test_missing_occupancy_is_unknown_not_unavailable(config):
    """Keep the entity available when occupancy is missing."""
    client = Mock()
    client.get_person_detected.side_effect = [True, None, False]
    with patch(
        "custom_components.thermal_vision.binary_sensor.ThermalVisionClient",
        return_value=client,
    ):
        sensor = ThermalVisionBinarySensor(None, config)

    for expected in (True, None, False):
        sensor.update(no_throttle=True)
        assert sensor.available
        assert sensor.is_on is expected


def test_binary_sensor_connection_failure_and_recovery(config, caplog):
    """Mark the occupancy sensor unavailable until it recovers."""
    client = Mock()
    client.call.side_effect = [ConnectionError("offline"), None]
    client.get_person_detected.return_value = False
    with patch(
        "custom_components.thermal_vision.binary_sensor.ThermalVisionClient",
        return_value=client,
    ):
        sensor = ThermalVisionBinarySensor(None, config)

    with caplog.at_level(
        logging.INFO, logger="custom_components.thermal_vision.entity"
    ):
        sensor.update(no_throttle=True)
        assert not sensor.available
        sensor.update(no_throttle=True)

    assert sensor.available
    assert sensor.is_on is False
    assert (
        len([record for record in caplog.records if record.name.endswith(".entity")])
        == 2
    )


def test_missing_temperature_is_unknown_not_unavailable(config):
    """Keep the entity available when the sensor temperature is missing."""
    config[CONF_STATE] = ATTR_SENSOR_TEMP
    client = Mock()
    client.get_raw.return_value = [20.0] * 64
    client.get_temp.return_value = None
    with patch(
        "custom_components.thermal_vision.sensor.ThermalVisionClient",
        return_value=client,
    ):
        sensor = ThermalVisionSensor(None, config)

    sensor.update(no_throttle=True)

    assert sensor.available
    assert sensor.native_value is None


def test_invalid_pixel_data_makes_sensor_unavailable(config):
    """Mark the sensor unavailable when the pixel count is invalid."""
    client = Mock()
    client.get_raw.return_value = [20.0]
    with patch(
        "custom_components.thermal_vision.sensor.ThermalVisionClient",
        return_value=client,
    ):
        sensor = ThermalVisionSensor(None, config)

    sensor.update(no_throttle=True)

    assert not sensor.available


@pytest.mark.parametrize(
    "entity_type", [ThermalVisionSensor, ThermalVisionBinarySensor]
)
@pytest.mark.parametrize("payload", [None, [], {"data": None}, {"data": [20.0]}])
def test_malformed_responses_mark_entities_unavailable(config, entity_type, payload):
    """Mark both entity types unavailable for malformed responses."""
    response = Mock()
    response.json.return_value = payload
    with patch(
        "custom_components.thermal_vision.client.requests.get", return_value=response
    ):
        sensor = entity_type(None, config)
        sensor.update(no_throttle=True)

    assert not sensor.available
