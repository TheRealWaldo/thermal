"""Tests for thermal sensor availability and state."""

import unittest
from unittest.mock import Mock, patch

from requests.exceptions import ConnectionError

from homeassistant.const import CONF_HOST, CONF_NAME, CONF_VERIFY_SSL

from custom_components.thermal_vision.binary_sensor import ThermalVisionBinarySensor
from custom_components.thermal_vision.client import ThermalVisionClient
from custom_components.thermal_vision.const import (
    ATTR_AVG,
    ATTR_SENSOR_TEMP,
    CONF_STATE,
)
from custom_components.thermal_vision.sensor import ThermalVisionSensor


class ThermalSensorTests(unittest.TestCase):
    """Test entity behavior across connection failures."""

    def setUp(self):
        config = {
            CONF_HOST: "http://example.test",
            CONF_NAME: "Thermal",
            CONF_VERIFY_SSL: False,
            CONF_STATE: ATTR_AVG,
        }
        self.sensor = ThermalVisionSensor(None, config)
        self.binary_sensor = ThermalVisionBinarySensor(None, config)

    def test_sensor_connection_failure_and_recovery(self):
        client = Mock()
        client.call.side_effect = [
            ConnectionError("offline"),
            ConnectionError("offline"),
            None,
        ]
        client.get_raw.return_value = [20.0] * 64
        client.get_temp.return_value = None
        client.get_person_detected.return_value = None
        self.sensor._client = client

        with self.assertLogs(
            "custom_components.thermal_vision.entity", level="INFO"
        ) as logs:
            self.sensor._update()
            self.assertFalse(self.sensor.available)
            self.sensor._update()
            self.sensor._update()

        self.assertTrue(self.sensor.available)
        self.assertEqual(self.sensor.native_value, 20.0)
        self.assertEqual(len(logs.records), 2)

    def test_missing_occupancy_is_unknown_not_unavailable(self):
        client = Mock()
        client.get_person_detected.side_effect = [True, None, False]
        self.binary_sensor._client = client

        for expected in (True, None, False):
            self.binary_sensor._update()
            self.assertTrue(self.binary_sensor.available)
            self.assertIs(self.binary_sensor.is_on, expected)

    def test_binary_sensor_connection_failure_and_recovery(self):
        client = Mock()
        client.call.side_effect = [ConnectionError("offline"), None]
        client.get_person_detected.return_value = False
        self.binary_sensor._client = client

        with self.assertLogs("custom_components.thermal_vision.entity", level="INFO"):
            self.binary_sensor._update()
            self.assertFalse(self.binary_sensor.available)
            self.binary_sensor._update()

        self.assertTrue(self.binary_sensor.available)
        self.assertFalse(self.binary_sensor.is_on)

    def test_missing_temperature_is_unknown_not_unavailable(self):
        self.sensor._state_type = ATTR_SENSOR_TEMP
        client = Mock()
        client.get_raw.return_value = [20.0] * 64
        client.get_temp.return_value = None
        self.sensor._client = client

        self.sensor._update()

        self.assertTrue(self.sensor.available)
        self.assertIsNone(self.sensor.native_value)

    def test_invalid_pixel_data_makes_sensor_unavailable(self):
        client = Mock()
        client.get_raw.return_value = [20.0]
        self.sensor._client = client

        with self.assertLogs("custom_components.thermal_vision.entity", level="INFO"):
            self.sensor._update()

        self.assertFalse(self.sensor.available)

    def test_malformed_responses_mark_entities_unavailable(self):
        for entity in (self.sensor, self.binary_sensor):
            for payload in (None, [], {"data": None}, {"data": [20.0]}):
                with self.subTest(entity=type(entity).__name__, payload=payload):
                    entity._client = ThermalVisionClient("http://example.test")
                    response = Mock()
                    response.json.return_value = payload
                    with patch(
                        "custom_components.thermal_vision.client.requests.get",
                        return_value=response,
                    ):
                        entity._update()
                    self.assertFalse(entity.available)


if __name__ == "__main__":
    unittest.main()
