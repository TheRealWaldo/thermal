"""Thermal Vision API client."""

from urllib.parse import urljoin

import requests


class ThermalVisionClient:
    """Fetch thermal data from the device."""

    def __init__(self, base_url, verify_ssl=False):
        """Initialize the client."""
        self._timeout = 1
        self._base_url = base_url
        self._verify_ssl = verify_ssl

        self._pixels = None
        self._temp = None
        self._person_detected = None

    def call(self):
        """Fetch and decode the device data."""
        response = requests.get(
            urljoin(self._base_url, "raw"),
            stream=True,
            timeout=self._timeout,
            verify=self._verify_ssl,
        )
        response.raise_for_status()
        decoded = response.json()

        if not isinstance(decoded, dict) or not isinstance(decoded.get("data"), str):
            raise TypeError("Thermal sensor response must contain string pixel data")

        if "temp" in decoded:
            self._temp = decoded["temp"]
        else:
            self._temp = None

        if "person_detected" in decoded:
            self._person_detected = decoded["person_detected"]
        else:
            self._person_detected = None

        self._pixels = [float(x) for x in decoded["data"].split(",")]

    def get_temp(self):
        """Return the sensor temperature."""
        return self._temp

    def get_raw(self):
        """Return the thermal pixels."""
        return self._pixels

    def get_person_detected(self):
        """Return the reported occupancy."""
        return self._person_detected
